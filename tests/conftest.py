"""Shared synthetic orbit request and explicit reference identity checks."""

from pathlib import Path

import pytest

from thermodensity.orbit.schemas import OrbitSimulationRequest


def pytest_addoption(parser):
    parser.addoption(
        "--expect-spacewx-original",
        action="store_true",
        help="Expect original SpaceWx provenance in JB2008 tests. Does not switch engines.",
    )


def pytest_sessionstart(session):
    if session.config.getoption("--expect-spacewx-original"):
        from thermodensity.services import model_service

        meta = model_service.Jb2008().get_metadata()
        if (meta.package_name, meta.package_version) != (
            "SpaceWx Fortran",
            "SpaceWx-b18c1607239d",
        ):
            raise pytest.UsageError("SpaceWx reference adapter required before running models")


@pytest.fixture
def orbit_request():
    path = Path(__file__).parent / "fixtures/orbit/synthetic_request.json"
    return OrbitSimulationRequest.model_validate_json(path.read_text())
