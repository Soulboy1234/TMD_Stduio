"""Ascending-node boundaries in synthetic two-body trajectories."""

from datetime import timedelta
from math import pi, sqrt
from threading import Event

import numpy as np
import pytest

from thermodensity.core.config import AppSettings
from thermodensity.orbit.atmosphere import ConstantEnvironment
from thermodensity.orbit.constants import MU
from thermodensity.orbit.propagation import OrbitPropagator
from thermodensity.orbit.schemas import OrbitSimulationRequest
from thermodensity.services.desktop_workspace import DesktopWorkspace


def propagate(request, initial):
    payload = request.model_dump(mode="json")
    payload.update(initial_state=initial, end=request.initial_state.epoch + timedelta(seconds=6000))
    config = OrbitSimulationRequest.model_validate(payload)
    points = []
    result = OrbitPropagator().propagate(
        config, ConstantEnvironment(0, "synthetic"), Event(), lambda _: None, points.extend
    )
    assert result.status == "completed", result.termination_reason
    assert result.actual_end == config.end
    assert points[-1]["elapsed_s"] == 6000
    orbits = result.diagnostics["orbit_statistics"]
    cursor = 0
    for orbit in orbits:
        assert orbit["start_s"] == cursor < orbit["end_s"]
        assert np.isfinite(orbit["mean_total_decay_m_s"])
        assert orbit["mean_drag_decay_m_s"] == 0
        cursor = orbit["end_s"]
    assert cursor == 6000
    return orbits


@pytest.mark.parametrize(
    "inclination,eccentricity,argp,nu",
    [
        (51.6, 0, 0, 0),
        (51.6, 0, 0, 360),
        (51.6, 0, 90, 270),
        (51.6, 0, 180, 180),
        (51.6, 0.01, 90, 270),
        (0, 0, 90, 270),
        (180, 0, 90, 270),
    ],
)
def test_starting_on_node_preserves_full_period(orbit_request, inclination, eccentricity, argp, nu):
    initial = orbit_request.initial_state.model_dump()
    initial.update(i_deg=inclination, e=eccentricity, argp_deg=argp, nu_deg=nu)
    orbits = propagate(orbit_request, initial)
    assert [o["complete"] for o in orbits] == [True, False]
    period = 2 * pi * sqrt((initial["a_km"] * 1000) ** 3 / MU)
    assert orbits[0]["end_s"] == pytest.approx(period, abs=1e-6)
    assert abs(orbits[0]["mean_total_decay_m_s"]) < 1e-9


def cartesian(epoch, z_m, vz_m_s):
    # Hold speed fixed so the period remains the circular reference value.
    speed_squared = MU / 6778137
    return {
        "mode": "cartesian",
        "epoch": epoch,
        "frame": "GCRS",
        "position_km": [6778.137, 0, z_m / 1000],
        "velocity_km_s": [0, sqrt(speed_squared - vz_m_s**2) / 1000, vz_m_s / 1000],
    }


@pytest.mark.parametrize(
    "z_m,vz_m_s,complete",
    [
        (-1e-9, 6000, [True, False]),
        (-1e-5, 6000, [True, False]),
        (-4.5e-4, 6000, [True, False]),
        (4.5e-4, 6000, [True, False]),
        (-0.000600, 6000, [True, False]),
        (-0.000601, 6000, [False, True, False]),
        (-0.01, 6000, [False, True, False]),
        (-1e-9, 0.001, [False, True, False]),
        (0.01, 6000, [False, False]),
        (0, -6000, [False, False]),
    ],
)
def test_node_resolution_depends_on_crossing_time(orbit_request, z_m, vz_m_s, complete):
    initial = cartesian(orbit_request.initial_state.epoch, z_m, vz_m_s)
    orbits = propagate(orbit_request, initial)
    assert [o["complete"] for o in orbits] == complete
    if len(complete) == 3:
        # The short initial partial orbit is resolved even at nanometre displacement.
        assert orbits[0]["end_s"] == pytest.approx(-z_m / vz_m_s, abs=1e-7)


@pytest.mark.parametrize("mode", ["elements", "cartesian"])
def test_service_saves_complete_run_at_ascending_node(tmp_path, orbit_request, mode):
    raw = orbit_request.model_dump(mode="json")
    raw.update(end="2025-01-01T00:03:00Z", output_step_s=60)
    if mode == "elements":
        raw["initial_state"].update(e=0.01, argp_deg=90, nu_deg=270)
    else:
        raw["initial_state"] = cartesian(raw["initial_state"]["epoch"], -1e-5, 6000)
    workspace = DesktopWorkspace.open(AppSettings(data_root=tmp_path / "isolated"))
    try:
        service = workspace.orbit
        assert service.preflight(raw)["allowed"]
        run_id = service.run(raw, Event(), lambda _: None)["run_id"]
        saved = service.results(run_id)
        manifest = saved["manifest"]
        assert manifest["status"] == "completed", manifest["termination_reason"]
        assert manifest["partial"] is False
        assert manifest["actual_end"] == "2025-01-01T00:03:00+00:00"
        np.testing.assert_array_equal(saved["columns"]["elapsed_s"], [0, 60, 120, 180])
    finally:
        workspace.close()
