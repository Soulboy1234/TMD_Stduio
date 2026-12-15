"""Synthetic orbital checks for leap-aware orientation, valid events and comparison."""

from datetime import UTC, datetime, timedelta
from threading import Event

import numpy as np
import pytest

from thermodensity.core.config import AppSettings
from thermodensity.orbit.atmosphere import ConstantEnvironment
from thermodensity.orbit.frames import EarthOrientation, rotation_state
from thermodensity.orbit.propagation import OrbitPropagator
from thermodensity.orbit.schemas import OrbitSimulationRequest
from thermodensity.services.desktop_workspace import DesktopWorkspace


def test_orientation_interpolates_in_tai_including_derivative_stencil():
    # Synthetic 2016 leap day: DUT1 changes by 1 s plus a small physical trend.
    day = datetime(2016, 12, 31, tzinfo=UTC)
    midnight = day + timedelta(days=1)
    eop = EarthOrientation(
        "iers",
        "synthetic leap fixture",
        (
            (day, -0.4, 0, 0),
            (midnight, 0.599, 0.25, -0.5),
            (midnight + timedelta(days=1), 0.598, 0.5, -1),
        ),
    )
    for sec in (43200, 86399, 86399.75):
        stamp = day + timedelta(seconds=sec)
        f = sec / 86401
        dut1, xp, yp = eop.at(stamp)
        assert dut1 == pytest.approx(-0.4 - 0.001 * f, abs=1e-10)
        assert xp == pytest.approx(np.deg2rad(0.25 * f / 3600), abs=1e-15)
        assert yp == pytest.approx(np.deg2rad(-0.5 * f / 3600), abs=1e-15)
    assert eop.at(midnight)[0] == pytest.approx(0.599, abs=1e-12)
    # A naive datetime stencil spans two SI seconds instead of one over this midnight.
    for stamp in (midnight - timedelta(seconds=0.25), midnight):
        matrix, derivative = rotation_state(stamp, eop)
        assert np.linalg.norm(derivative @ [6778137, 0, 0]) == pytest.approx(494.27, abs=0.01)
        assert np.linalg.norm(derivative @ matrix.T + matrix @ derivative.T) < 1e-10


@pytest.mark.parametrize("step", [60, 0.1])
@pytest.mark.parametrize("gap,expected", [(100, 1.276818435), (1000, 12.769565)])
def test_dop853_initial_probe_is_not_a_crossing(orbit_request, step, gap, expected):
    # Independent two-body Kepler solution + WGS84 height root for this fixed epoch.
    raw = orbit_request.model_dump()
    raw["initial_state"].update(
        i_deg=0, e=0.01, nu_deg=270, a_km=(6378137 + 120000 + gap) / (1 - 0.01**2) / 1000
    )
    raw["integration"]["max_step_s"] = step
    raw.update(end="2025-01-01T00:01:00Z", output_step_s=1)
    rows = []
    result = OrbitPropagator().propagate(
        OrbitSimulationRequest.model_validate(raw),
        ConstantEnvironment(0, "drag disabled"),
        Event(),
        lambda _: None,
        rows.extend,
    )
    assert result.status == "stopped" and result.termination_reason.startswith("lower_altitude")
    assert 0 <= expected - rows[-1]["elapsed_s"] < 0.001
    assert rows[-1]["altitude_m"] >= 120000


def test_tangent_probe_near_model_ceiling_skips_outside_samples(orbit_request):
    class Air(ConstantEnvironment):
        def sample(self, epoch, latitude_deg, longitude_deg, altitude_m):
            assert 300000 <= altitude_m <= 460000
            return super().sample(epoch, latitude_deg, longitude_deg, altitude_m)

        def breakpoints(self, start, end):
            return (start + timedelta(seconds=30),)

    raw = orbit_request.model_dump()
    raw["initial_state"].update(i_deg=0, a_km=6838.127)
    raw["forces"]["drag"] = True
    raw["spacecraft"]["area_m2"]["value"] = 0
    raw.update(end="2025-01-01T00:01:00Z", output_step_s=1, stop_altitude_km=300)
    rows = []
    result = OrbitPropagator().propagate(
        OrbitSimulationRequest.model_validate(raw),
        Air(4e-12, "synthetic", (300000, 460000)),
        Event(),
        lambda _: None,
        rows.extend,
    )
    assert result.status == "completed"
    assert len(rows) == 61 and rows[30]["input_boundary"] == 1
    assert max(row["altitude_m"] for row in rows) < 459991


@pytest.fixture
def service(tmp_path):
    workspace = DesktopWorkspace.open(AppSettings(data_root=tmp_path / "isolated"))
    try:
        yield workspace.orbit
    finally:
        workspace.close()


@pytest.mark.parametrize("second", [60, 120])
@pytest.mark.parametrize("hour", [0, 23])
def test_boundary_budget_matches_unique_output_nodes(service, orbit_request, second, hour):
    start = orbit_request.initial_state.epoch.replace(hour=hour, minute=59)
    end = start + timedelta(seconds=180)
    payload = orbit_request.model_dump(mode="json")
    payload["initial_state"]["epoch"] = start.isoformat()
    payload.update(end=end.isoformat(), output_step_s=60)
    payload["spacecraft"]["area_m2"] = dict(
        mode="series",
        unit="m2",
        source="synthetic",
        samples=[
            (start.isoformat(), 10),
            ((start + timedelta(seconds=second)).isoformat(), 30),
            (end.isoformat(), 30),
        ],
    )
    assert service.preflight(payload)["estimated_output_points"] == 4
    run = service.run(payload, Event(), lambda _: None)["run_id"]
    data = service.results(run)["columns"]
    np.testing.assert_array_equal(data["elapsed_s"], [0, 60, 120, 180])
    np.testing.assert_array_equal(
        data["input_boundary"], [0, int(second == 60), int(second == 120), 0]
    )
    assert data["area_m2"][second // 60] == 30
    with pytest.raises(ValueError):
        service.results(run, budget=2)


def test_comparison_requires_drag_and_actual_density_change(service, orbit_request):
    raw = orbit_request.model_dump(mode="json")
    raw.update(end="2025-01-01T00:03:00Z", output_step_s=60)

    def submit(enabled, density, source):
        raw["forces"]["drag"] = enabled
        raw["environment"].update(density_kg_m3=density, source=source)
        return service.run(raw, Event(), lambda _: None)["run_id"]

    def compare(a, b):
        return service.compare(dict(a=a, b=b), Event(), lambda _: None)

    a = submit(False, 4e-12, "synthetic")
    b = submit(False, 8e-12, "synthetic")
    off = compare(a, b)
    assert off["maximum_distance_m"] == 0 and not off["density_only_controls"]
    assert "均关闭阻力" in off["warning"]
    assert [run["model_name"] for run in off["runs"]] == ["未计算密度", "未计算密度"]
    c = submit(True, 4e-12, "synthetic")
    assert "forces" in compare(a, c)["confounding_controls"]
    assert not compare(c, submit(True, 4e-12, "metadata only"))["density_only_controls"]
    assert compare(c, submit(True, 8e-12, "synthetic"))["density_only_controls"]
    raw["spacecraft"]["area_m2"]["value"] = 0
    assert not compare(submit(True, 4e-12, "zero area"), submit(True, 8e-12, "zero area"))[
        "density_only_controls"
    ]
