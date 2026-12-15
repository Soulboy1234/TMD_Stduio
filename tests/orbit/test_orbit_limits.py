"""Synthetic SI fixtures: frame equivalence, discontinuities and failure propagation."""

from datetime import UTC, datetime, timedelta
from threading import Event
from unittest.mock import Mock

import numpy as np
import pytest

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.orbit import propagation as solver
from thermodensity.orbit.atmosphere import ConstantEnvironment
from thermodensity.orbit.comparison import compare_trajectories
from thermodensity.orbit.elements import elements_to_state, state_to_elements
from thermodensity.orbit.forces import drag
from thermodensity.orbit.frames import EarthOrientation, geographic_state
from thermodensity.orbit.ground_track import ground_track
from thermodensity.orbit.naming import simulation_name
from thermodensity.orbit.presets import height_elements, preset
from thermodensity.orbit.schemas import InitialState, Parameter, SpacecraftConfig
from thermodensity.orbit.spacecraft import SpacecraftProvider
from thermodensity.orbit.spatial_track import spatial_track
from thermodensity.orbit.state import initial_gcrs
from thermodensity.orbit.time_system import OrbitClock, duration_end, utc_jd

T = datetime(2025, 1, 1, tzinfo=UTC)
END = T + timedelta(days=1)
EOP = EarthOrientation("simplified_zero", "synthetic")
ROW = (T, 0, 0, 0)


def test_equatorial_eastbound_state_matches_itrs_si():
    # At longitude and latitude zero, up is +X and east is +Y in ITRS.
    geo = InitialState(
        mode="geographic",
        epoch=T,
        longitude_deg=0,
        latitude_deg=0,
        altitude_km=400,
        speed_km_s=7.2,
        heading_deg=90,
        flight_path_deg=0,
        velocity_kind="earth_relative",
    )
    cart = InitialState(
        mode="cartesian",
        frame="ITRS",
        epoch=T,
        position_km=(6778.137, 0, 0),
        velocity_km_s=(0, 7.2, 0),
    )
    actual = initial_gcrs(geo, EOP)
    np.testing.assert_allclose(actual, initial_gcrs(cart, EOP), atol=1e-8, rtol=0)
    assert not actual.flags.writeable
    with pytest.raises(ValueError, match="underground"):
        initial_gcrs(cart.model_copy(update={"position_km": (6378, 0, 0)}), EOP)


@pytest.mark.parametrize(
    "key,value,error",
    [
        ("latitude", 90, "pole"),
        ("latitude", -90, "pole"),
        ("speed_m_s", 0, "outside"),
        ("longitude", 181, "outside"),
        ("altitude_m", -1, "outside"),
        ("flight_path_deg", 91, "outside"),
        ("heading_deg", np.nan, "finite"),
        ("velocity_kind", "relative", "velocity_kind"),
    ],
)
def test_bad_geographic_state(key, value, error):
    data = dict(
        longitude=0,
        latitude=0,
        altitude_m=400000,
        speed_m_s=7500,
        heading_deg=90,
        flight_path_deg=0,
        velocity_kind="inertial_enu",
        stamp=T,
        eop=EOP,
    )
    with pytest.raises(ValueError, match=error):
        geographic_state(**(data | {key: value}))


@pytest.mark.parametrize(
    "mode,rows,reason",
    [
        ("auto", (), "require iers"),
        ("simplified_zero", (ROW,), "ignored"),
        ("iers", (ROW, ROW), "increasing"),
        ("iers", (ROW, (END, 1.01, 0, 0)), "DUT1"),
        ("iers", (ROW, (END, 0, 0, -5.1)), "polar"),
        ("iers", (ROW, (END, np.nan, 0, 0)), "DUT1"),
    ],
)
def test_invalid_eop(mode, rows, reason):
    with pytest.raises(ValueError, match=reason):
        EarthOrientation(mode, "synthetic", rows)


def test_stencil_needs_extra_half_second_and_utc_limits():
    eop = EarthOrientation("iers", "synthetic", (ROW, (END, 0, 0, 0)))
    with pytest.raises(ValueError, match="missing coverage"):
        eop.check_stencil(T, END)
    eop.check_stencil(T + timedelta(seconds=0.5), END - timedelta(seconds=0.5))
    with pytest.raises(ValueError, match="leap second"):
        OrbitClock(datetime(2016, 12, 31, 23, 59, 59, tzinfo=UTC)).at(1)
    with pytest.raises(ValueError, match="follow epoch"):
        OrbitClock(T).validate_window(T)
    with pytest.raises(ValueError, match="ERFA"):
        utc_jd(T.replace(year=2500))


@pytest.mark.parametrize(
    "unit,value", [("seconds", 86400), ("minutes", 1440), ("hours", 24), ("days", 1)]
)
def test_si_duration(unit, value):
    assert duration_end(T, value, unit) == END


@pytest.mark.parametrize(
    "unit,value", [("months", 1.5), ("hours", 0), ("years", 1), ("days", np.inf)]
)
def test_invalid_duration(unit, value):
    with pytest.raises(ValueError, match="duration"):
        duration_end(T, value, unit)


@pytest.mark.parametrize(
    "changes,error",
    [
        ({"valid_end": T}, "valid_end"),
        ({"model": "x"}, "constant density"),
        ({"kind": "model"}, "model ID"),
        ({"scenario": "historical"}, "hypothetical"),
        ({"snapshot": [{"name": "x", "components": [], "sources": []}]}, "invalid period"),
        ({"model_options": [("x", "a"), ("x", "b")]}, "duplicate"),
        ({"drivers": [("Ap", ()), ("Ap", ())]}, "duplicate"),
    ],
)
def test_contradictory_environment(orbit_request, changes, error):
    env = orbit_request.environment
    with pytest.raises(ValueError, match=error):
        type(env).model_validate(env.model_dump() | changes)


def test_input_representation_and_combined_boundary_budget(orbit_request):
    data = orbit_request.initial_state.model_dump()
    for change, reason in [({"e": None}, "missing"), ({"frame": "ITRS"}, "Cartesian")]:
        with pytest.raises(ValueError, match=reason):
            InitialState.model_validate(data | change)
    with pytest.raises(ValueError, match="maximum"):
        type(orbit_request).model_validate(orbit_request.model_dump() | {"output_step_s": 0.1})
    req = orbit_request.model_copy(update={"output_step_s": 0.288})
    craft = SpacecraftProvider(req.spacecraft, T, END)
    env = Mock()
    env.breakpoints.return_value = [T + timedelta(microseconds=1)]
    with pytest.raises(ValueError, match="budget"):
        solver.output_schedule(req, craft, env)


def test_cd_area_mass_equivalence(orbit_request):
    for mode in ("series", "constant"):
        with pytest.raises(ValueError, match="parameter"):
            Parameter(mode=mode, unit="1", source="synthetic")
    ratio = SpacecraftConfig(
        parameterization="area_mass_ratio_cd",
        cd=orbit_request.spacecraft.cd,
        area_mass_ratio_m2_kg=Parameter(value=0.02, unit="m2/kg", source="synthetic"),
    )
    for craft in (ratio, orbit_request.spacecraft):
        k = SpacecraftProvider(craft, T, END).parameters_at(T).cd_area_over_mass_m2_kg
        assert k == pytest.approx(0.044, abs=1e-16)
        np.testing.assert_allclose(
            drag(2e-12, k, np.array([0.0, 7500.0, 0.0])), [0, -2.475e-6, 0], rtol=1e-14, atol=0
        )
    for density, k in [(-1, 0.02), (np.nan, 0.02), (1, -0.1), (1, np.inf)]:
        with pytest.raises(ValueError, match="drag"):
            drag(density, k, np.ones(3))


@pytest.mark.parametrize(
    "operation,reason",
    [
        (lambda: height_elements(400, 1), "偏心率"),
        (lambda: preset("missing", T.isoformat()), "未知"),
        (lambda: simulation_name(3), "文本"),
        (lambda: elements_to_state(7e6, 0, 181, 0, 0, 0), "elements"),
        (lambda: state_to_elements(np.full(6, np.nan)), "six finite"),
        (lambda: ground_track([1, 2], [1]), "aligned"),
        (lambda: ground_track([1, 2], [1, 2], [1], max_gap_s=5), "UTC"),
        (lambda: spatial_track([[1, 2]], [0], None, Event()), "aligned"),
        (lambda: compare_trajectories({"time_utc": [0]}, {"time_utc": [0.001]}), "no exact"),
    ],
)
def test_no_silent_coercion_or_resampling(operation, reason):
    with pytest.raises(ValueError, match=reason):
        operation()


def test_track_cancellation():
    cancel = Event()
    cancel.set()
    with pytest.raises(SimulationCancelled):
        spatial_track(np.ones((4, 3)), np.arange(4), None, cancel)
    during_simplification = Mock()
    during_simplification.is_set.side_effect = [False, True]
    with pytest.raises(SimulationCancelled):
        spatial_track(np.ones((4, 3)), np.arange(4), None, during_simplification)


@pytest.mark.parametrize("issue", ["integrator failed", "cannot resolve"])
def test_failed_step_retains_only_initial_sample(orbit_request, monkeypatch, issue):
    stepper = Mock(status="failed")
    stepper.step.return_value = "synthetic"
    if issue == "cannot resolve":
        stepper.step.side_effect = solver.Boundary(0, "synthetic boundary")
    monkeypatch.setattr(solver, "DOP853", Mock(return_value=stepper))
    points = []
    result = solver.OrbitPropagator().propagate(
        orbit_request,
        ConstantEnvironment(4e-12, "synthetic"),
        Event(),
        lambda _: None,
        points.extend,
    )
    assert result.status == "failed" and issue in result.termination_reason
    assert result.actual_end == T and len(points) == 1


def test_writer_error_is_not_retried(orbit_request):
    writer = Mock(side_effect=OSError("disk full"))
    with pytest.raises(OSError, match="disk full"):
        solver.OrbitPropagator().propagate(
            orbit_request.model_copy(
                update={"output_step_s": 0.1, "end": T + timedelta(seconds=20)}
            ),
            ConstantEnvironment(4e-12, "synthetic"),
            Event(),
            lambda _: None,
            writer,
        )
    writer.assert_called_once()
    assert len(writer.call_args.args[0]) == 128
