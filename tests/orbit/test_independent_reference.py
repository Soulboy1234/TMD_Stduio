"""Frozen Orekit outputs; runtime tests need neither a JVM nor a network."""

import json
from datetime import timedelta
from pathlib import Path
from threading import Event
from unittest.mock import patch

import numpy as np
import pytest

from thermodensity.orbit.atmosphere import ConstantEnvironment
from thermodensity.orbit.propagation import OrbitPropagator
from thermodensity.orbit.schemas import OrbitSimulationRequest
from thermodensity.orbit.time_system import utc


@pytest.mark.parametrize("case", ["two_body", "j2", "constant_drag"])
def test_orekit_24h_reference(orbit_request, case):
    reference = json.loads(
        (Path(__file__).parents[1] / "fixtures/orbit/orekit_12_2_1.json").read_text()
    )
    payload = orbit_request.model_dump(mode="json")
    epoch = utc(reference["epoch_utc"])
    payload["initial_state"] = {
        "mode": "cartesian",
        "frame": "GCRS",
        "epoch": epoch.isoformat(),
        "position_km": [v / 1000 for v in reference["initial_gcrs_si"][:3]],
        "velocity_km_s": [v / 1000 for v in reference["initial_gcrs_si"][3:]],
    }
    payload["end"] = (epoch + timedelta(days=1)).isoformat()
    payload["environment"].update(valid_start=epoch.isoformat(), valid_end=payload["end"])
    payload["forces"] = {
        "j2": case != "two_body",
        "drag": case == "constant_drag",
        "corotation": False,
    }
    request = OrbitSimulationRequest.model_validate(payload)
    points = []
    with patch(
        "thermodensity.orbit.propagation.rotation_state", return_value=(np.eye(3), np.zeros((3, 3)))
    ):
        result = OrbitPropagator().propagate(
            request,
            ConstantEnvironment(4e-12, "synthetic Orekit reference"),
            Event(),
            lambda _: None,
            lambda batch: points.extend(batch),
        )
    assert result.status == "completed", result
    expected = np.array(reference["samples"][case])
    np.testing.assert_allclose([p["elapsed_s"] for p in points], expected[:, 0], atol=1e-7)
    actual_r = np.array([p["position_gcrs_m"] for p in points])
    actual_v = np.array([p["velocity_gcrs_m_s"] for p in points])
    assert np.max(np.linalg.norm(actual_r - expected[:, 1:4], axis=1)) < 10
    assert np.max(np.linalg.norm(actual_v - expected[:, 4:7], axis=1)) < 0.02
