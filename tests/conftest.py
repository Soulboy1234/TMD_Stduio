"""Shared synthetic orbit request; no observations or real model drivers."""

from pathlib import Path

import pytest

from thermodensity.orbit.schemas import OrbitSimulationRequest


@pytest.fixture
def orbit_request():
    path = Path(__file__).parent / "fixtures/orbit/synthetic_request.json"
    return OrbitSimulationRequest.model_validate_json(path.read_text())
