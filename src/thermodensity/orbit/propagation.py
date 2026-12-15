"""DOP853 Cowell propagation with accepted-step progress and bounded chunk output."""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from math import sqrt
from threading import Event
from time import perf_counter
from typing import Any

import numpy as np
from scipy.integrate import DOP853
from scipy.optimize import brentq

from thermodensity.core.schemas import FloatArray
from thermodensity.orbit.atmosphere import PreparedEnvironment
from thermodensity.orbit.constants import EARTH_RADIUS_M, MU
from thermodensity.orbit.elements import period, state_to_elements
from thermodensity.orbit.events import safe_endpoint
from thermodensity.orbit.forces import drag, gravity, j2
from thermodensity.orbit.frames import geodetic, rotation, rotation_state
from thermodensity.orbit.gravity_field import Harmonics
from thermodensity.orbit.schemas import OrbitSimulationRequest
from thermodensity.orbit.spacecraft import SpacecraftProvider
from thermodensity.orbit.state import initial_gcrs
from thermodensity.orbit.time_system import OrbitClock, utc

Point = dict[str, Any]
Sink = Callable[[list[Point]], None]
_ORBIT_BOUNDARY_TOL_S = 1e-7


class Boundary(Exception):
    def __init__(self, time: float, reason: str) -> None:
        super().__init__(reason)
        self.time = time


class Cancelled(Exception):
    pass


@dataclass(frozen=True)
class PropagationResult:
    status: str
    actual_end: datetime
    termination_reason: str
    diagnostics: dict[str, Any]


def output_schedule(
    request: OrbitSimulationRequest,
    spacecraft: SpacecraftProvider,
    environment: PreparedEnvironment,
) -> tuple[set[float], list[float]]:
    """Merge regular and forcing samples on the UTC microsecond lattice.

    Both callers have already validated a continuous, leap-free simulation window.
    Use identical keys for budget, segment boundaries and mandatory output labels.
    """
    start, end = utc(request.initial_state.epoch), utc(request.end)
    us = timedelta(microseconds=1)
    duration_us = (end - start) // us
    interval_us = round(min(request.output_step_s, duration_us / 1e6) * 1_000_000)
    boundaries = {
        (stamp - start) // us
        for stamp in (*spacecraft.breakpoints(start, end), *environment.breakpoints(start, end))
        if start < stamp < end
    }
    targets = boundaries | set(range(0, duration_us, interval_us)) | {duration_us}
    if request.assessment:
        targets.update(range(0, duration_us, 86400000000))
    if len(targets) > 300001:
        raise ValueError("output: input boundaries exceed the 300001-point budget")
    return {t / 1e6 for t in boundaries}, [t / 1e6 for t in sorted(targets)]


class OrbitPropagator:
    def __init__(self, field: Harmonics | None = None):
        self.field = field

    def propagate(
        self,
        request: OrbitSimulationRequest,
        environment: PreparedEnvironment,
        cancel_event: Event,
        progress: Callable[[object], None],
        sink: Sink,
    ) -> PropagationResult:
        if (self.field is None) != (request.forces.egm96 is None):
            raise ValueError("EGM96: missing or unexpected gravity field")
        clock = OrbitClock(request.initial_state.epoch)
        clock.validate_window(request.end)
        eop = request.eop.provider()
        # Derivative stencil needs data outside the simulation interval.
        eop.check_stencil(clock.epoch, request.end)
        spacecraft = SpacecraftProvider(request.spacecraft, clock.epoch, request.end)
        step_limit = getattr(environment, "step_limit", None)
        sample_stage = getattr(environment, "sample_stage", environment.sample)
        forcing_breaks, targets = output_schedule(request, spacecraft, environment)
        end = targets[-1]
        y = np.concatenate((initial_gcrs(request.initial_state, eop), np.zeros(4)))
        initial_elements = state_to_elements(y[:6])
        lower = max(request.stop_altitude_km * 1000, environment.altitude_range_m[0])
        upper = environment.altitude_range_m[1]
        calls = accepted = retries = 0
        started = perf_counter()
        initial_energy = float(y[3:6] @ y[3:6] / 2 - MU / np.linalg.norm(y[:3]))
        initial_h = np.cross(y[:3], y[3:6])
        energy_drift = h_drift = 0.0
        pending: list[Point] = []
        last_output = -1.0
        last_point: Point | None = None
        equatorial = abs(np.sin(np.deg2rad(initial_elements.inclination_deg))) < 1e-8
        orbit_definition = (
            "continuous inertial phase integral"
            if equatorial
            else "GCRS ascending equator crossing"
        )
        orbit_statistics: list[dict[str, Any]] = []
        previous_boundary = (0.0, initial_elements.semimajor_axis_m, 0.0)
        # Compare the local time to the ascending node at the root solver's resolution.
        # A fixed distance threshold can hide a real short arc at low vertical speed.
        starts_at_node = y[5] > 0 and abs(y[2]) <= y[5] * _ORBIT_BOUNDARY_TOL_S
        first_partial = not (equatorial or starts_at_node)
        crossings = 0
        t = 0.0
        segment_end = end
        segment_stamp = clock.at(segment_end)

        def context(time: float, state: FloatArray, *, left_limit: bool = False) -> Point:
            nonlocal calls
            stamp = clock.at(time)
            # Take the left limit only for forcing fields; geometry uses the true epoch.
            # datetime rounds stage times to microseconds. A stage just before
            # the endpoint can therefore already carry its label; it still
            # belongs to the left-hand continuous segment, including the final one.
            input_stamp = (
                stamp - timedelta(microseconds=1)
                if left_limit and stamp == segment_stamp
                else stamp
            )
            r, rd = rotation_state(stamp, eop)
            fixed_position = r @ state[:3]
            fixed_velocity = r @ state[3:6] + rd @ state[:3]
            lon, lat, height = geodetic(fixed_position)
            if not np.all(np.isfinite(state)):
                raise ValueError(f"non-finite state at {stamp}")
            if height < lower or height > upper:
                raise Boundary(time, "lower_altitude" if height < lower else "model_upper_altitude")
            body = spacecraft.parameters_at(input_stamp)
            relative_fixed = fixed_velocity if request.forces.corotation else r @ state[3:6]
            density_std = None
            density, driver_values = 0.0, "{}"
            ad = np.zeros(3)
            if request.forces.drag:
                evaluate = sample_stage if left_limit else environment.sample
                air = evaluate(input_stamp, lat, lon, height)
                calls += 1
                density_std = air.density_std_kg_m3
                density, driver_values = air.density_kg_m3, air.drivers
                if not np.isfinite(density) or density < 0:
                    raise ValueError(f"invalid density at {stamp}: {density}")
                ad = r.T @ drag(density, body.cd_area_over_mass_m2_kg, relative_fixed)
            aj = r.T @ j2(fixed_position) if request.forces.j2 else np.zeros(3)
            ag = r.T @ self.field.acceleration(fixed_position) if self.field else gravity(state[:3])
            return {
                "time_utc": stamp.isoformat(),
                "elapsed_s": time,
                "input_boundary": float(time in forcing_breaks),
                "position_gcrs_m": state[:3].copy(),
                "velocity_gcrs_m_s": state[3:6].copy(),
                "position_itrs_m": fixed_position,
                "velocity_itrs_m_s": fixed_velocity,
                "earth_x_gcrs": r[0].copy(),
                "earth_y_gcrs": r[1].copy(),
                "earth_z_gcrs": r[2].copy(),
                "longitude_deg": lon,
                "latitude_deg": lat,
                "altitude_m": height,
                "density_kg_m3": density if request.forces.drag else None,
                **({"density_std_kg_m3": density_std} if density_std is not None else {}),
                "relative_speed_m_s": float(np.linalg.norm(relative_fixed)),
                **asdict(body),
                "gravity_m_s2": ag,
                "j2_m_s2": aj,
                "drag_m_s2": ad,
                "drivers_json": driver_values,
                "drag_acceleration_m_s2": float(np.linalg.norm(ad)),
                "drag_force_n": float(np.linalg.norm(ad)) * body.mass_kg
                if body.mass_kg is not None
                else None,
            }

        # Reject invalid initial altitude before starting; no partial result is fabricated.
        context(0, y)

        def rhs(time: float, state: FloatArray) -> FloatArray:
            if cancel_event.is_set():
                raise Cancelled()
            c = context(time, state, left_limit=True)
            ad = c["drag_m_s2"]
            energy = float(state[3:6] @ state[3:6] / 2 - MU / np.linalg.norm(state[:3]))
            a = -MU / (2 * energy)
            work = float(state[3:6] @ ad)
            return np.concatenate(
                (
                    state[3:6],
                    c["gravity_m_s2"] + c["j2_m_s2"] + ad,
                    np.array(
                        [
                            work,
                            float(np.linalg.norm(ad)),
                            2 * a * a / MU * work,
                            float(
                                np.linalg.norm(np.cross(state[:3], state[3:6]))
                                / np.dot(state[:3], state[:3])
                            ),
                        ]
                    ),
                )
            )

        def output(time: float, state: FloatArray) -> None:
            nonlocal last_output, energy_drift, h_drift, last_point
            if round(time * 1e6) == round(last_output * 1e6):
                return
            point = context(time, state)
            elements = state_to_elements(state[:6])
            point.update(asdict(elements))
            energy = float(state[3:6] @ state[3:6] / 2 - MU / np.linalg.norm(state[:3]))
            point.update(
                {
                    "specific_energy_j_kg": energy,
                    "period_s": period(elements.semimajor_axis_m),
                    "perigee_reference_height_m": elements.semimajor_axis_m
                    * (1 - elements.eccentricity)
                    - EARTH_RADIUS_M,
                    "apogee_reference_height_m": elements.semimajor_axis_m
                    * (1 + elements.eccentricity)
                    - EARTH_RADIUS_M,
                    "drag_work_j_kg": float(state[6]),
                    "cumulative_drag_delta_v_m_s": float(state[7]),
                    "drag_semimajor_change_m": float(state[8]),
                    "total_semimajor_change_m": elements.semimajor_axis_m
                    - initial_elements.semimajor_axis_m,
                    "inertial_phase_rad": float(state[9]),
                }
            )
            energy_drift = max(energy_drift, abs((energy - initial_energy) / initial_energy))
            h_drift = max(
                h_drift,
                float(
                    np.linalg.norm(np.cross(state[:3], state[3:6]) - initial_h)
                    / np.linalg.norm(initial_h)
                ),
            )
            pending.append(point)
            last_point, last_output = point, time
            if len(pending) >= 128:
                sink(pending)
                pending.clear()

        breaks = sorted(forcing_breaks) + [end]
        status, reason = "completed", "end_time"
        atol = (
            [request.integration.position_atol_m] * 3
            + [request.integration.velocity_atol_m_s] * 3
            + [1e-7, 1e-9, 1e-4, 1e-10]
        )
        try:
            output(0.0, y)
            cursor = 1
            for segment_end in breaks:
                segment_stamp = clock.at(segment_end)
                first_step: float | None = None
                solver: Any = None
                while t < segment_end - 1e-9:
                    if cancel_event.is_set():
                        raise Cancelled()
                    try:
                        if solver is None:
                            solver = DOP853(
                                rhs,
                                t,
                                y,
                                segment_end,
                                max_step=request.integration.max_step_s,
                                first_step=first_step,
                                rtol=request.integration.rtol,
                                atol=atol,
                            )
                        if step_limit:
                            solver.max_step = min(request.integration.max_step_s, step_limit(t))
                        message = solver.step()
                        if solver.status == "failed":
                            raise ValueError(f"integrator failed at {clock.at(t)}: {message}")
                        dense = solver.dense_output()
                    except Boundary as boundary:
                        retries += 1
                        # SciPy's initial Euler probe can exceed max_step. Restart with
                        # an explicit first step bounded by the *actual* rejected stage,
                        # including errors in the dense-output stages.
                        dt = boundary.time - t
                        if dt <= 0 or t + dt / 2 == t:
                            raise ValueError(
                                f"cannot resolve {boundary} near {t:g} s"
                            ) from boundary
                        if solver is not None and dt < 1e-3:
                            # A rejected RK stage is not an accepted trajectory.
                            # Independently check a second-order local prediction with
                            # acceleration from the safe side only (no model extrapolation).
                            acceleration = rhs(t, y)[3:6]
                            trial = y[:3] + dt * (y[3:6] + 0.5 * dt * acceleration)
                            predicted = geodetic(rotation(clock.at(boundary.time), eop) @ trial)[2]
                            if predicted < lower or predicted > upper:
                                status = "stopped"
                                reason = (
                                    "lower_altitude"
                                    if predicted < lower
                                    else "model_upper_altitude"
                                ) + "; last safe state, local crossing estimate <0.001 s"
                                break
                        first_step = min(dt / 2, request.integration.max_step_s, segment_end - t)
                        solver = None
                        continue
                    old_t, old_y = t, y
                    t, crossing_reason = safe_endpoint(
                        dense, t, float(solver.t), lower, upper, clock, eop
                    )
                    y = np.asarray(dense(t)) if crossing_reason else solver.y.copy()
                    if crossing_reason:
                        status, reason = "stopped", crossing_reason
                    accepted += 1
                    crossing = None
                    if equatorial and y[9] >= (crossings + 1) * 2 * np.pi:
                        crossing = brentq(
                            lambda x, interpolant=dense, target=(crossings + 1) * 2 * np.pi: float(
                                interpolant(x)[9] - target
                            ),
                            old_t,
                            t,
                            xtol=_ORBIT_BOUNDARY_TOL_S,
                        )
                    elif (
                        not equatorial
                        and old_y[2] < 0 <= y[2]
                        and y[5] > 0
                        # Do not solve a known start again: rounding can move it past xtol.
                        and not (starts_at_node and old_t <= _ORBIT_BOUNDARY_TOL_S)
                    ):
                        crossing = brentq(
                            lambda x, interpolant=dense: float(interpolant(x)[2]),
                            old_t,
                            t,
                            xtol=_ORBIT_BOUNDARY_TOL_S,
                        )
                    if (
                        crossing is not None
                        and crossing > previous_boundary[0] + _ORBIT_BOUNDARY_TOL_S
                    ):
                        crossing_y = np.asarray(dense(crossing))
                        crossing_a = state_to_elements(crossing_y[:6]).semimajor_axis_m
                        begin, begin_a, begin_drag = previous_boundary
                        orbit_statistics.append(
                            {
                                "start_s": begin,
                                "end_s": crossing,
                                "complete": not first_partial,
                                "mean_total_decay_m_s": (crossing_a - begin_a) / (crossing - begin),
                                "mean_drag_decay_m_s": (float(crossing_y[8]) - begin_drag)
                                / (crossing - begin),
                            }
                        )
                        previous_boundary = (crossing, crossing_a, float(crossing_y[8]))
                        first_partial = False
                        crossings += 1
                    while cursor < len(targets) and targets[cursor] <= t + 1e-9:
                        target = targets[cursor]
                        output(target, np.asarray(dense(target)))
                        cursor += 1
                    if accepted % 20 == 0:
                        progress(
                            f"轨道传播 {100 * t / end:.2f}% · {clock.at(t).isoformat()} "
                            f"· 模型调用 {calls}"
                        )
                    if crossing_reason:
                        break
                if status == "stopped":
                    break
        except Cancelled:
            status, reason = "cancelled", "user_cancelled; partial accepted trajectory"
        except OSError:
            # Preserve the writer's last committed chunk; never retry a half-written batch.
            raise
        except Exception as error:
            status, reason = (
                "failed",
                f"{type(error).__name__} at {clock.at(t).isoformat()}: {error}",
            )
        # Append the last accepted endpoint, independent of the output sampling interval.
        if t > last_output + 1e-7:
            try:
                output(t, y)
            except (Boundary, ValueError) as error:
                status, reason = "failed", f"endpoint diagnostics: {error}"
        if pending:
            sink(pending)
        if last_point is not None and last_output > previous_boundary[0] + _ORBIT_BOUNDARY_TOL_S:
            begin, begin_a, begin_drag = previous_boundary
            orbit_statistics.append(
                {
                    "start_s": begin,
                    "end_s": last_output,
                    "complete": False,
                    "mean_total_decay_m_s": (last_point["semimajor_axis_m"] - begin_a)
                    / (last_output - begin),
                    "mean_drag_decay_m_s": (last_point["drag_semimajor_change_m"] - begin_drag)
                    / (last_output - begin),
                }
            )
        return PropagationResult(
            status,
            clock.at(last_output if last_output >= 0 else 0),
            reason,
            {
                "model_calls": calls,
                "accepted_steps": accepted,
                "boundary_retries": retries,
                "runtime_seconds": perf_counter() - started,
                "maximum_relative_energy_change": energy_drift,
                "maximum_relative_angular_momentum_change": h_drift,
                "last_altitude_m": last_point["altitude_m"] if last_point else None,
                "initial_period_s": 2 * np.pi * sqrt(initial_elements.semimajor_axis_m**3 / MU),
                "orbit_definition": orbit_definition,
                "orbit_statistics": orbit_statistics,
            },
        )
