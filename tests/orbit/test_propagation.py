"""Independent Kepler solution, secular J2 theory and analytic drag reference."""

from dataclasses import replace
from math import cos, pi, sqrt
from threading import Event

import numpy as np
import pytest

from thermodensity.orbit.atmosphere import ConstantEnvironment
from thermodensity.orbit.constants import EARTH_RADIUS_M, J2, MU
from thermodensity.orbit.forces import drag, j2
from thermodensity.orbit.propagation import OrbitPropagator
from thermodensity.orbit.schemas import OrbitSimulationRequest
from thermodensity.orbit.state import initial_gcrs


def modified(request, **updates):
    return OrbitSimulationRequest.model_validate({**request.model_dump(mode="json"), **updates})


def run(request, event=None, environment=None, progress=lambda x: None):
    points = []
    result = OrbitPropagator().propagate(
        request,
        environment or ConstantEnvironment(4e-12, "synthetic"),
        event or Event(),
        progress,
        lambda batch: points.extend(batch),
    )
    return result, points


def test_24h_circular_kepler(orbit_request):
    result, points = run(orbit_request)
    assert result.status == "completed", result
    initial = initial_gcrs(orbit_request.initial_state, orbit_request.eop.provider())
    a = np.linalg.norm(initial[:3])
    n = sqrt(MU / a**3)
    t = np.array([p["elapsed_s"] for p in points])
    expected = np.cos(n * t)[:, None] * initial[:3] + np.sin(n * t)[:, None] * initial[3:] / n
    velocity = -n * np.sin(n * t)[:, None] * initial[:3] + np.cos(n * t)[:, None] * initial[3:]
    position_error = np.linalg.norm(
        np.array([p["position_gcrs_m"] for p in points]) - expected, axis=1
    )
    velocity_error = np.linalg.norm(
        np.array([p["velocity_gcrs_m_s"] for p in points]) - velocity, axis=1
    )
    assert np.max(position_error) < 10
    assert np.max(velocity_error) < 0.02
    assert result.diagnostics["maximum_relative_energy_change"] < 1e-9
    assert result.diagnostics["maximum_relative_angular_momentum_change"] < 1e-9
    assert t[-1] == pytest.approx(86400)


def test_eccentric_kepler_independent_newton(orbit_request):
    initial = {**orbit_request.initial_state.model_dump(), "a_km": 7500, "e": 0.05, "i_deg": 0}
    request = modified(orbit_request, initial_state=initial)
    result, points = run(request)
    assert result.status == "completed"
    # Independently solve Kepler's equation E-e sin(E)=n t in the equatorial plane.
    e, a = 0.05, 7500e3
    t = np.array([p["elapsed_s"] for p in points])
    mean = sqrt(MU / a**3) * t
    eccentric = mean.copy()
    for _ in range(12):
        eccentric -= (eccentric - e * np.sin(eccentric) - mean) / (1 - e * np.cos(eccentric))
    expected = np.column_stack(
        (a * (np.cos(eccentric) - e), a * sqrt(1 - e * e) * np.sin(eccentric), t * 0)
    )
    assert (
        np.max(np.linalg.norm(np.array([p["position_gcrs_m"] for p in points]) - expected, axis=1))
        < 10
    )


def test_drag_analytic_scaling():
    r = EARTH_RADIUS_M + 400e3
    speed = sqrt(MU / r)
    velocity = np.array([0, speed, 0])
    acceleration = drag(4e-12, 2.2 * 10 / 500, velocity)
    # Independent 40-digit Decimal arithmetic with WGS84 mu.
    assert np.linalg.norm(acceleration) == pytest.approx(5.174997035085009e-6, rel=1e-12)
    assert 2 * r * r / MU * float(velocity @ acceleration) * 86400 == pytest.approx(
        -790.406438804356, abs=1e-9
    )
    np.testing.assert_allclose(drag(8e-12, 0.044, velocity), 2 * acceleration)
    np.testing.assert_allclose(drag(4e-12, 0.088, velocity), 2 * acceleration)
    np.testing.assert_array_equal(drag(4e-12, 0.044, np.zeros(3)), np.zeros(3))
    assert float(acceleration @ velocity) < 0


def test_j2_secular_precession(orbit_request):
    # Freeze the J2 axis to inertial z in this test to match the secular formula.
    from unittest.mock import patch

    request = modified(orbit_request, forces={"j2": True, "drag": False, "corotation": False})
    with patch(
        "thermodensity.orbit.propagation.rotation_state", return_value=(np.eye(3), np.zeros((3, 3)))
    ):
        result, points = run(request)
    assert result.status == "completed"
    ascending = np.unwrap(np.deg2rad([p["raan_deg"] for p in points]))
    slope = np.polyfit([p["elapsed_s"] for p in points], ascending, 1)[0]
    a = orbit_request.initial_state.a_km * 1000
    theory = -1.5 * J2 * sqrt(MU / a**3) * (EARTH_RADIUS_M / a) ** 2 * cos(51.6 * pi / 180)
    assert slope == pytest.approx(theory, rel=0.01)
    assert j2(np.array([a, 0, 0]))[0] < 0


def test_output_interval_independence_and_cancel(orbit_request):
    request = modified(orbit_request, end="2025-01-01T02:00:23Z")
    _, coarse = run(request)
    _, fine = run(modified(request, output_step_s=60))
    actual = {p["elapsed_s"]: p for p in fine}
    for point in coarse:
        np.testing.assert_allclose(
            point["position_gcrs_m"], actual[point["elapsed_s"]]["position_gcrs_m"], atol=1e-6
        )
    assert coarse[-1]["elapsed_s"] == pytest.approx(7223)
    event = Event()
    result, points = run(request, event, progress=lambda _: event.set())
    assert result.status == "cancelled"
    assert 0 < points[-1]["elapsed_s"] < 7223


def test_trial_domain_guard_and_bad_density(orbit_request):
    request = modified(
        orbit_request,
        end="2025-01-01T02:00:00Z",
        forces={"j2": False, "drag": True, "corotation": False},
    )

    class Air:
        altitude_range_m = (390e3, 1000e3)
        provenance = {}

        def sample(self, epoch, latitude_deg, longitude_deg, altitude_m):
            assert 390e3 <= altitude_m <= 1000e3
            return ConstantEnvironment(4e-8, "synthetic stress").sample(
                epoch, latitude_deg, longitude_deg, altitude_m
            )

        def breakpoints(self, start, end):
            return ()

    result, points = run(request, environment=Air())
    assert result.status == "stopped", result
    assert points[-1]["altitude_m"] >= 390e3
    assert result.diagnostics["boundary_retries"] > 0
    with pytest.raises(ValueError, match="invalid density"):
        run(request, environment=replace(ConstantEnvironment(0, "bad"), density_kg_m3=float("nan")))
    # Invalid initial environments are refused before any trajectory is committed.


def test_step_convergence_and_area_discontinuity(orbit_request):
    start = orbit_request.initial_state.epoch
    end = start.replace(hour=1)
    middle = start.replace(minute=30)
    base = modified(orbit_request, end=end, forces={"j2": False, "drag": True, "corotation": False})
    spacecraft = base.spacecraft.model_dump(mode="json")
    spacecraft["area_m2"] = {
        "mode": "series",
        "unit": "m2",
        "source": "synthetic step",
        "interpolation": "step",
        "samples": [[start.isoformat(), 10], [middle.isoformat(), 30], [end.isoformat(), 30]],
    }
    coupled = modified(base, spacecraft=spacecraft)
    _, points = run(coupled)
    node = next(p for p in points if abs(p["elapsed_s"] - 1800) < 1e-7)
    assert node["area_m2"] == 30 and node["input_boundary"] == 1
    _, first = run(modified(base, end=middle))
    second_payload = base.model_dump(mode="json")
    second_payload["initial_state"] = {
        "mode": "cartesian",
        "epoch": middle.isoformat(),
        "frame": "GCRS",
        "position_km": (first[-1]["position_gcrs_m"] / 1000).tolist(),
        "velocity_km_s": (first[-1]["velocity_gcrs_m_s"] / 1000).tolist(),
    }
    second_payload["spacecraft"]["area_m2"]["value"] = 30
    _, second = run(OrbitSimulationRequest.model_validate(second_payload))
    np.testing.assert_allclose(
        points[-1]["position_gcrs_m"], second[-1]["position_gcrs_m"], atol=0.001
    )
    for step in (30, 15):
        integration = {**coupled.integration.model_dump(), "max_step_s": step}
        _, refined = run(modified(coupled, integration=integration))
        np.testing.assert_allclose(
            points[-1]["position_gcrs_m"], refined[-1]["position_gcrs_m"], atol=0.01
        )
        assert points[-1]["drag_work_j_kg"] == pytest.approx(
            refined[-1]["drag_work_j_kg"], abs=1e-5
        )


def test_dense_interior_threshold_excursion(orbit_request):
    from unittest.mock import patch

    from thermodensity.orbit.events import safe_endpoint
    from thermodensity.orbit.time_system import OrbitClock

    def dense(t):
        # Both endpoints 10 m above threshold, middle 10 m below it.
        return np.array([EARTH_RADIUS_M + 120e3 - 10 + 80 * (t - 0.5) ** 2, 0, 0, 0, 0, 0])

    with patch("thermodensity.orbit.events.rotation", return_value=np.eye(3)):
        time, reason = safe_endpoint(
            dense,
            0,
            1,
            120e3,
            1000e3,
            OrbitClock(orbit_request.initial_state.epoch),
            orbit_request.eop.provider(),
        )
    expected = 0.5 - sqrt(10 / 80)
    assert reason.startswith("lower_altitude")
    assert 0 <= expected - time < 1e-4
    assert dense(time)[0] - EARTH_RADIUS_M >= 120e3


def test_corotation_relative_speed_matches_earth_rotation(orbit_request):
    from datetime import timedelta

    radius = EARTH_RADIUS_M + 400000
    initial = orbit_request.initial_state.model_copy(update={"a_km": radius / 1000, "i_deg": 0})
    base = modified(
        orbit_request,
        initial_state=initial.model_dump(mode="json"),
        end=(initial.epoch + timedelta(seconds=1)).isoformat(),
        output_step_s=1,
        forces={"drag": True, "j2": False, "corotation": True},
    )
    _, rotating = run(base)
    _, stationary = run(modified(base, forces={"drag": True, "j2": False, "corotation": False}))
    speed = sqrt(MU / radius)
    # Independent rigid Earth spin estimate; full ERFA adds small precession/nutation terms.
    expected = speed - 7.292115e-5 * radius
    assert rotating[0]["relative_speed_m_s"] == pytest.approx(expected, abs=0.1)
    assert stationary[0]["relative_speed_m_s"] == pytest.approx(speed, abs=1e-7)
    assert rotating[0]["drag_acceleration_m_s2"] / stationary[0][
        "drag_acceleration_m_s2"
    ] == pytest.approx(
        (expected / speed) ** 2,
        abs=3e-5,
    )
