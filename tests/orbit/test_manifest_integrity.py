"""Offline synthetic orbit evidence. No real orbit, model, drivers or external inputs."""

import json
from threading import Event

import h5netcdf
import pytest

from thermodensity.core.config import AppSettings
from thermodensity.core.files import file_sha256
from thermodensity.services.backup_service import create_backup, restore_backup
from thermodensity.services.desktop_workspace import DesktopWorkspace

SCIENTIFIC_FILES = {
    "request.json",
    "spacecraft_snapshot.json",
    "eop_snapshot.json",
    "environment_snapshot.json",
    "diagnostics.json",
    "trajectory.nc",
}


@pytest.fixture
def saved(tmp_path, orbit_request):
    workspace = DesktopWorkspace.open(AppSettings(data_root=tmp_path / "source"))
    try:
        service = workspace.orbit
        payload = orbit_request.model_dump(mode="json")
        payload["forces"]["drag"] = True
        payload.update(end="2025-01-01T00:02:00Z", output_step_s=60)
        run = service.run(payload, Event(), lambda _: None)
        assert set(run["manifest"]["sha256"]) == SCIENTIFIC_FILES
        run_id = run["run_id"]
        yield service, run_id, service.store.directory(run_id)
    finally:
        workspace.close()


@pytest.mark.parametrize("legacy", [False, True])
def test_changed_trajectory_without_hash_is_not_scientific_data(saved, legacy):
    service, run, directory = saved
    if legacy:
        directory = directory.rename(directory.parent / run)
    path = directory / "manifest.json"
    manifest = json.loads(path.read_bytes())
    if legacy:
        manifest.pop("schema_version")
        path.write_text(json.dumps(manifest), "utf-8")
    window = service.comparison_windows.save((run,), {"elapsed_s": [0]}, [0])
    original = service.results(run)["columns"]["density_kg_m3"][0]
    assert original > 0
    with h5netcdf.File(directory / "trajectory.nc", "a") as file:
        file.variables["density_kg_m3"][0] = original * 100
    with pytest.raises(ValueError, match="SHA-256"):
        service.results(run)
    del manifest["sha256"]["trajectory.nc"]
    path.write_text(json.dumps(manifest), "utf-8")
    before = {file.name: file_sha256(file) for file in directory.iterdir()}
    for read in (
        lambda: service.results(run),
        lambda: service.sample_at(run, 0.0),
        lambda: service.track_points(run_id=run, window_id=None, offset=0),
        lambda: service.averages(run, Event()),
        lambda: service.request_snapshot(run),
        lambda: service.compare({"a": run, "b": run}, Event(), lambda _: None),
        lambda: service.compare_density(run, run, Event(), lambda _: None),
        lambda: service.comparison_window(window, 0),
        lambda: service.export(run, Event()),
        lambda: service.rerun_payload(run),
    ):
        with pytest.raises(ValueError, match="SHA-256.*trajectory.nc"):
            read()
    assert not (service.data_root / "exports" / "orbits" / run).exists()
    assert any("trajectory.nc" in item for item in service.store.recover())
    assert {file.name: file_sha256(file) for file in directory.iterdir()} == before


def test_manifest_requires_each_scientific_file_and_known_version(saved):
    service, run, directory = saved
    path = directory / "manifest.json"
    manifest = json.loads(path.read_bytes())
    for name in sorted(SCIENTIFIC_FILES):
        subset = manifest["sha256"].copy()
        del subset[name]
        path.write_text(json.dumps(manifest | {"sha256": subset}), "utf-8")
        with pytest.raises(ValueError, match=f"SHA-256.*{name}"):
            service.results(run)
    for changed in (
        {"sha256": {}},
        {"sha256": None},
        {"schema_version": 99},
        {"schema_version": True},
    ):
        path.write_text(json.dumps(manifest | changed), "utf-8")
        with pytest.raises(ValueError, match="SHA-256|version"):
            service.results(run)


def test_calibration_required_when_recorded_even_if_file_and_digest_are_missing(saved):
    service, run, directory = saved
    path = directory / "manifest.json"
    manifest = json.loads(path.read_bytes())
    spacecraft = directory / "spacecraft_snapshot.json"
    value = json.loads(spacecraft.read_bytes()) | {"calibration": {"sha256": "a" * 64}}
    spacecraft.write_text(json.dumps(value), "utf-8")
    manifest["sha256"][spacecraft.name] = file_sha256(spacecraft)
    path.write_text(json.dumps(manifest), "utf-8")
    with pytest.raises(ValueError, match="SHA-256.*calibration.json"):
        service.results(run)


def test_bad_orbit_survives_backup_without_being_repaired_or_blocking_others(saved, tmp_path):
    service, run, directory = saved
    healthy = service.run(service.request_snapshot(run), Event(), lambda _: None)["run_id"]
    original = service.results(healthy)["columns"]["density_kg_m3"]
    path = directory / "manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["sha256"] = {}
    path.write_text(json.dumps(manifest), "utf-8")
    before = path.read_bytes()
    create_backup(service.data_root, tmp_path / "backup")
    restored = tmp_path / "restored"
    restore_backup(tmp_path / "backup", restored)
    workspace = DesktopWorkspace.open(AppSettings(data_root=restored))
    try:
        reopened = workspace.orbit
        assert any(run in item and "SHA-256" in item for item in reopened.history()["warnings"])
        assert {run, healthy} <= {row["run_id"] for row in reopened.history()["runs"]}
        with pytest.raises(ValueError, match="SHA-256"):
            reopened.results(run)
        assert (reopened.store.directory(run) / path.name).read_bytes() == before
        assert list(reopened.results(healthy)["columns"]["density_kg_m3"]) == list(original)
        assert path.read_bytes() == before
    finally:
        workspace.close()


@pytest.mark.parametrize("fault", ["disk-full", "missing-snapshot", "incomplete-manifest"])
def test_unverified_writes_stay_partial_and_leave_old_results_intact(saved, monkeypatch, fault):
    from thermodensity.services import orbit_service

    service, run_id, directory = saved
    payload = service.request_snapshot(run_id)
    original = orbit_service.write_json

    def fail(path, value):
        if fault == "disk-full" and path.name == "manifest.json":
            raise OSError("synthetic disk full")
        if fault == "missing-snapshot" and path.name == "diagnostics.json":
            return
        if fault == "incomplete-manifest" and path.name == "manifest.json":
            value = value | {"sha256": {}}
        original(path, value)

    monkeypatch.setattr(orbit_service, "write_json", fail)
    with pytest.raises((OSError, ValueError), match="synthetic disk full|SHA-256"):
        service.run(payload, Event(), lambda _: None)
    assert [row["run_id"] for row in service.history()["runs"]] == [run_id]
    (partial,) = directory.parent.glob(".*.partial")
    assert (partial / "trajectory.nc").exists()
    assert any(partial.name in warning for warning in service.store.recover())
    assert service.results(run_id)["total"] == 3
    assert {directory, partial} == set(directory.parent.iterdir())
