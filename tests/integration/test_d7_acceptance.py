"""Synthetic registry fixtures for the D.7 gate, with no rights or numerical claims."""

import json
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from thermodensity.core.files import file_sha256
from thermodensity.core.schemas import DensityField, DriverMode, ProvenanceStatus
from thermodensity.models.base import ModelStatus, ResolvedDrivers, ValidationReport
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.jb2008 import Jb2008
from thermodensity.models.nrlmsis21 import Nrlmsis21
from thermodensity.models.registry import ModelRegistry


class SyntheticAdapter:
    def __init__(self, adapter, density):
        self.metadata = adapter.get_metadata()
        self.density = density
        self.status = ModelStatus.EXPERIMENTAL

    def get_metadata(self):
        return replace(
            self.metadata,
            status=self.status,
            required_drivers=(),
            optional_drivers=(),
            available_outputs=("density",),
            license_status="synthetic fixture label",
        )

    def calculate(self, request, drivers):
        return DensityField(
            request, self.metadata.model_version, np.full(request.shape, self.density)
        )

    def validate_inputs(self, request, drivers):
        return ValidationReport()


class SyntheticProvider:
    def resolve(self, request, metadata):
        return ResolvedDrivers(
            {}, request.driver_mode, "synthetic fixture", (), ProvenanceStatus.PARTIAL
        )


@pytest.fixture
def verify_phase3(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    return import_module("scripts.acceptance.verify_phase3")


@pytest.fixture
def scene(tmp_path, monkeypatch, verify_phase3):
    # Powers of ten give an exact log ratio and exercise the negative A − B direction.
    nrl, jb = SyntheticAdapter(Nrlmsis21(), 1e-12), SyntheticAdapter(Jb2008(), 1e-11)
    backend = tmp_path / "fixture-backend"
    backend.write_text("synthetic backend bytes")
    impls = tuple(
        replace(
            implementation,
            adapter_type=type(adapter),
            research_use_basis="synthetic test evidence",
            backend_files=((backend.name, file_sha256(backend)),),
        )
        for implementation, adapter in zip(verify_phase3.D7_IMPLEMENTATIONS, (nrl, jb), strict=True)
    )
    monkeypatch.setattr(verify_phase3, "D7_IMPLEMENTATIONS", impls)
    monkeypatch.setattr(
        verify_phase3,
        "distribution",
        lambda name: SimpleNamespace(locate_file=lambda path: tmp_path / path),
    )
    monkeypatch.setattr(
        verify_phase3,
        "find_spec",
        lambda name: SimpleNamespace(origin=tmp_path / name / "__init__.py"),
    )
    from_config = verify_phase3.SimulationService.from_config

    def from_fixture_config(*, data_root):
        service = from_config(data_root=data_root)
        service.models.registry = ModelRegistry((nrl, jb))
        service.models.resolver = DriverResolver(
            {
                ("nrlmsis21", DriverMode.DATABASE): SyntheticProvider(),
                ("jb2008", DriverMode.AUTOMATIC): SyntheticProvider(),
            }
        )
        return service

    monkeypatch.setattr(verify_phase3.SimulationService, "from_config", from_fixture_config)
    return nrl, jb


@pytest.mark.parametrize(
    ("nrl_status", "expected_names"),
    [
        (ModelStatus.EXPERIMENTAL, ("NRLMSIS 2.1", "JB2008")),
        (ModelStatus.AVAILABLE, ("JB2008",)),
    ],
)
def test_d7_rejects_experimental_before_computing(
    scene, nrl_status, expected_names, tmp_path, monkeypatch, capsys, verify_phase3
):
    scene[0].status, scene[1].status = nrl_status, ModelStatus.EXPERIMENTAL

    def fail(*args):
        pytest.fail("comparison must not run")

    monkeypatch.setattr(verify_phase3, "run_pair", fail)
    with pytest.raises(SystemExit) as error:
        verify_phase3.main(["--d7", "--data-root", str(tmp_path)])
    assert error.value.code != 0
    stderr = capsys.readouterr().err
    assert stderr.count("status is experimental") == len(expected_names)
    assert all(name in stderr for name in expected_names)


def test_d7_continues_to_phase3_comparison(scene, tmp_path, capsys, verify_phase3):
    scene[0].status = scene[1].status = ModelStatus.AVAILABLE

    verify_phase3.main(["--d7", "--data-root", str(tmp_path)])
    result = json.loads(capsys.readouterr().out)
    for model in ("nrlmsis21", "jb2008"):
        assert result["checks"][model]["initial_status"] == "success"
        assert result["checks"][model]["model_status"] == "available"
        assert result["checks"][model]["shape"] == [91, 180]
    for name, expected in (
        ("absolute_difference", -9e-12),
        ("relative_difference", -90.0),
        ("log10_ratio", -1.0),
    ):
        assert result["comparison"][name]["masked"] == 0
        assert result["comparison"][name]["min"] == expected
        assert result["comparison"][name]["max"] == expected


def test_d7_checks_presence_provenance_and_exact_backend(
    scene, tmp_path, monkeypatch, verify_phase3
):
    nrl, jb = scene
    nrl.status = jb.status = ModelStatus.AVAILABLE
    original_metadata = nrl.get_metadata
    registry = ModelRegistry((nrl,))
    monkeypatch.setattr(
        nrl, "get_metadata", lambda: replace(original_metadata(), package_version="0.13.1")
    )
    assert "pymsis 0.13.1" in "\n".join(verify_phase3.d7_blockers(registry))
    assert any(
        "JB2008" in reason and "missing" in reason for reason in verify_phase3.d7_blockers(registry)
    )
    monkeypatch.setattr(nrl, "get_metadata", original_metadata)
    (tmp_path / "fixture-backend").write_text("changed backend bytes")
    nrl_spec, jb_spec = verify_phase3.D7_IMPLEMENTATIONS
    monkeypatch.setattr(
        verify_phase3, "D7_IMPLEMENTATIONS", (replace(nrl_spec, research_use_basis=None), jb_spec)
    )
    blockers = "\n".join(verify_phase3.d7_blockers(ModelRegistry((nrl, jb))))
    assert "local academic non-commercial research basis" in blockers
    assert "backend fingerprint mismatch" in blockers


def test_default_entry_preserves_experimental_comparison(
    scene, tmp_path, monkeypatch, verify_phase3
):
    scene[0].status = scene[1].status = ModelStatus.EXPERIMENTAL

    class ComparisonStarted(Exception):
        pass

    def start(*args):
        raise ComparisonStarted

    monkeypatch.setattr(verify_phase3, "run_pair", start)
    with pytest.raises(ComparisonStarted):
        verify_phase3.main(["--data-root", str(tmp_path)])
