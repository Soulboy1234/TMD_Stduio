"""Isolated workspace tests; model coupling uses a synthetic third adapter only."""

from datetime import timedelta
from threading import Event

import numpy as np
import pytest

from thermodensity.core.config import AppSettings
from thermodensity.core.schemas import DensityField, DriverMode
from thermodensity.models.base import DriverRequirement, ModelMetadata, ValidationReport
from thermodensity.models.registry import ModelRegistry
from thermodensity.orbit.schemas import Parameter, SpacecraftConfig
from thermodensity.orbit.spacecraft import SpacecraftProvider
from thermodensity.services.desktop_workspace import DesktopWorkspace
from thermodensity.services.orbit_service import OrbitService


@pytest.fixture
def service(tmp_path):
    workspace = DesktopWorkspace.open(AppSettings(data_root=tmp_path / "isolated"))
    yield OrbitService(workspace.simulation.models, workspace.settings.data_root)
    workspace.close()


def test_mixed_parameter_sampling(orbit_request):
    start, end = orbit_request.initial_state.epoch, orbit_request.end
    fields = orbit_request.spacecraft.model_dump(mode="json")
    fields["area_m2"] = {
        "mode": "series",
        "unit": "m2",
        "source": "synthetic",
        "interpolation": "step",
        "samples": [
            [start.isoformat(), 10],
            [(start + timedelta(hours=12)).isoformat(), 20],
            [end.isoformat(), 30],
        ],
    }
    provider = SpacecraftProvider(SpacecraftConfig.model_validate(fields), start, end)
    assert provider.parameters_at(
        start + timedelta(hours=11)
    ).cd_area_over_mass_m2_kg == pytest.approx(0.044)
    assert provider.parameters_at(
        start + timedelta(hours=12)
    ).cd_area_over_mass_m2_kg == pytest.approx(0.088)
    assert provider.parameters_at(end).area_m2 == 30
    with pytest.raises(ValueError, match="coverage"):
        provider.parameters_at(end + timedelta(seconds=1))
    # Interpolate B itself, then invert; do not interpolate 1/B.
    p = Parameter(
        mode="series",
        unit="kg/m2",
        source="synthetic",
        interpolation="linear",
        samples=((start, 10), (end, 30)),
    )
    provider = SpacecraftProvider(
        SpacecraftConfig(parameterization="ballistic_coefficient", ballistic_coefficient_kg_m2=p),
        start,
        end,
    )
    assert provider.parameters_at(
        start + timedelta(hours=12)
    ).cd_area_over_mass_m2_kg == pytest.approx(0.05)
    assert provider.parameters_at(start).mass_kg is None


@pytest.mark.parametrize("bad", ["duplicate", "unit", "negative", "missing"])
def test_parameter_rejection(orbit_request, bad):
    fields = orbit_request.spacecraft.model_dump(mode="json")
    if bad == "unit":
        fields["mass_kg"]["unit"] = "g"
    elif bad == "negative":
        fields["area_m2"]["value"] = -1
    elif bad == "missing":
        fields.pop("cd")
    else:
        with pytest.raises(ValueError, match="increasing"):
            Parameter(
                mode="series",
                unit="kg",
                source="synthetic",
                samples=((orbit_request.end, 1), (orbit_request.end, 2)),
            )
        return
    with pytest.raises(ValueError):
        SpacecraftProvider(
            SpacecraftConfig.model_validate(fields),
            orbit_request.initial_state.epoch,
            orbit_request.end,
        )


def test_store_history_hash_and_offline_reopen(service, orbit_request):
    payload = orbit_request.model_dump(mode="json")
    payload["end"] = "2025-01-01T00:10:23Z"
    preflight = service.preflight(payload)
    assert preflight["allowed"]
    result = service.run(payload, Event(), lambda _: None)
    run_id = result["run_id"]
    assert result["manifest"]["status"] == "completed", result
    raw = service.store.read(run_id)
    assert raw["columns"]["elapsed_s"][-1] == pytest.approx(623)
    assert len(raw["columns"]["elapsed_s"]) == 3
    assert service.store.repository.list_runs()[0]["run_id"] == run_id
    reopened = OrbitService(service.models, service.data_root)
    assert reopened.store.read(run_id)["total"] == 3
    assert reopened.rerun_payload(run_id)["parent_run_id"] == run_id
    file = service.store.directory(run_id) / "eop_snapshot.json"
    file.write_text("{}")
    with pytest.raises(ValueError, match="SHA-256"):
        service.store.read(run_id)
    with pytest.raises(ValueError):
        service.store.read("../escape")


def test_large_step_and_sparse_output_are_explicit_warnings(service, orbit_request):
    payload = orbit_request.model_dump(mode="json")
    payload["integration"]["max_step_s"] = 600
    payload["output_step_s"] = 3600
    warnings = service.preflight(payload)["warnings"]
    assert any("步长减半" in warning for warning in warnings)
    assert any("混叠" in warning for warning in warnings)


def test_generic_third_model_24h(service, orbit_request, monkeypatch):
    class Third:
        def get_metadata(self):
            return ModelMetadata(
                "third",
                "synthetic third",
                "1",
                None,
                "synthetic",
                "analytic fixture",
                (90, 900),
                (DriverRequirement("flux", "sfu", "synthetic", lambda stamp: (stamp,), 1, 400),),
                frozenset({DriverMode.MANUAL}),
                orbit_supported=True,
            )

        def validate_inputs(self, request, drivers):
            return ValidationReport()

        def calculate(self, request, drivers):
            assert request.time_utc.item().tzinfo is not None
            return DensityField(request, "1", np.asarray(4e-12 + drivers.values["flux"] * 1e-15))

    service.models.registry = ModelRegistry([Third()])
    payload = orbit_request.model_dump(mode="json")
    payload["forces"]["drag"] = True
    payload["environment"].update(
        {
            "kind": "model",
            "density_kg_m3": None,
            "model": "third",
            "drivers": [
                ["flux", [{"mode": "constant", "value": 100, "unit": "sfu", "source": "synthetic"}]]
            ],
        }
    )
    before = (
        service.models.history.list_runs() if hasattr(service.models.history, "list_runs") else None
    )
    result = service.run(payload, Event(), lambda _: None)
    assert result["manifest"]["status"] == "completed", result
    assert result["manifest"]["diagnostics"]["model_calls"] > 1000
    raw = service.store.read(result["run_id"])
    assert raw["columns"]["drag_work_j_kg"][-1] < 0
    assert raw["columns"]["density_kg_m3"][0] == pytest.approx(4.1e-12)
    assert service.models.history.list_runs() == before if before is not None else True

    from dataclasses import replace

    frozen = service.rerun_payload(result["run_id"])
    old = Third().get_metadata()
    monkeypatch.setattr(Third, "get_metadata", lambda self: replace(old, model_version="2"))
    with pytest.raises(ValueError, match="frozen rerun"):
        service.rerun_payload(result["run_id"])
    with pytest.raises(ValueError, match="frozen rerun"):
        service.run(frozen, Event(), print, frozen_run_id=result["run_id"])


def test_frozen_rerun_requires_content_hash_before_preparation(service, orbit_request, monkeypatch):
    from thermodensity.services import orbit_service

    payload = orbit_request.model_dump(mode="json")
    payload["end"] = "2025-01-01T00:01:00Z"
    run_id = service.run(payload, Event(), lambda _: None)["run_id"]
    service.rename(run_id, "x" * 200)
    frozen = service.rerun_payload(run_id)
    assert len(frozen["name"]) == 200
    monkeypatch.setattr(service, "prepare", lambda *args: pytest.fail("unexpected preparation"))
    with pytest.raises(ValueError, match="frozen rerun"):
        service.run({**frozen, "output_step_s": 1}, Event(), print, frozen_run_id=run_id)
    monkeypatch.setattr(orbit_service, "code_fingerprint", lambda: "0" * 64)
    with pytest.raises(ValueError, match="frozen rerun"):
        service.rerun_payload(run_id)
    with pytest.raises(ValueError, match="frozen rerun"):
        service.run(frozen, Event(), print, frozen_run_id=run_id)


def test_orbit_export_labels(service, orbit_request):
    import json
    from zipfile import ZipFile

    import h5netcdf

    payload = orbit_request.model_dump(mode="json")
    payload["end"] = "2025-01-01T00:01:00Z"
    run_id = service.run(payload, Event(), lambda _: None)["run_id"]
    pack = service.export(run_id, Event())
    with ZipFile(service.download(run_id, pack["export_id"])) as bundle:
        meta = json.loads(bundle.read("trajectory.csv.metadata.json"))
        headings = bundle.read("trajectory.csv").decode().splitlines()[0].split(",")
        assert set(headings) <= meta["units"].keys()
        assert meta["units"]["position_gcrs_m_x"] == "m"
        with h5netcdf.File(service.store.directory(run_id) / "trajectory.nc", "r") as nc:
            for name, label in (("time_utc", "UTC"), ("inertial_phase_rad", "rad")):
                assert meta["units"][name] == nc.variables[name].attrs["units"] == label
    assert meta["time_utc"]["precision"] == "microsecond"


@pytest.mark.parametrize("fraction", [".0000009", ".123456789", ",0000001"])
def test_reject_submicroseconds_before_timestamp_parsing(orbit_request, fraction):
    from thermodensity.orbit.schemas import OrbitSimulationRequest
    from thermodensity.orbit.time_system import utc

    stamp = f"2025-01-01T00:00:00{fraction}Z"
    with pytest.raises(ValueError, match="microsecond"):
        utc(stamp)
    payload = orbit_request.model_dump(mode="json")
    payload["initial_state"]["epoch"] = stamp
    with pytest.raises(ValueError, match="microsecond"):
        OrbitSimulationRequest.model_validate(payload)
    assert utc("2025-01-01T00:00:00.123456Z").microsecond == 123456


@pytest.mark.parametrize(
    "invalid", [1735689600.0000005, b"2025-01-01T00:00:00.0000009Z", "1735689600"]
)
def test_reject_numeric_or_binary_epochs(orbit_request, invalid):
    from thermodensity.orbit.schemas import InitialState
    from thermodensity.orbit.time_system import utc

    with pytest.raises(ValueError):
        utc(invalid)
    with pytest.raises(ValueError):
        InitialState.model_validate({**orbit_request.initial_state.model_dump(), "epoch": invalid})


def test_frozen_rerun_requires_all_numeric_dependencies(service, orbit_request, monkeypatch):
    from thermodensity.services import orbit_service

    payload = orbit_request.model_dump(mode="json")
    payload["end"] = "2025-01-01T00:01:00Z"
    run_id = service.run(payload, Event(), lambda _: None)["run_id"]
    real = orbit_service.version
    for name in ("thermodensity-studio", "scipy", "numpy", "pyerfa"):
        monkeypatch.setattr(
            orbit_service,
            "version",
            lambda dep, changed=name: "other" if changed == dep else real(dep),
        )
        with pytest.raises(ValueError, match="frozen rerun"):
            service.rerun_payload(run_id)


def test_frozen_rerun_requires_snapshot_digests_and_current_leap_table(
    service, orbit_request, monkeypatch
):
    import copy

    payload = orbit_request.model_dump(mode="json")
    payload["end"] = "2025-01-01T00:01:00Z"
    run_id = service.run(payload, Event(), lambda _: None)["run_id"]
    original = service.store.manifest(run_id)
    for key in ("environment_snapshot.json", "request.json", "leap_seconds"):
        record = copy.deepcopy(original)
        if key == "leap_seconds":
            record["time_data"]["leap_seconds"].pop()
        else:
            record["sha256"].pop(key)
        monkeypatch.setattr(service.store, "manifest", lambda _, saved=record: saved)
        with pytest.raises(ValueError, match="frozen rerun"):
            service.rerun_payload(run_id)
