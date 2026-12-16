"""Synthetic grid publication and relocation with real artifact registration."""

import errno
import json
from pathlib import Path
from shutil import copytree

import h5netcdf
import pytest
from test_grid_tasks import TIME, SampleAdapter

from thermodensity.core.exceptions import StorageError
from thermodensity.core.files import file_sha256
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.data.database.schema import initialize_database
from thermodensity.data.repositories.model_runs import ModelRunRepository, RunArtifact
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.registry import ModelRegistry
from thermodensity.services import export_service
from thermodensity.services.backup_service import create_backup, restore_backup, verify_backup
from thermodensity.services.model_service import ModelService
from thermodensity.services.simulation_service import SimulationService


@pytest.fixture
def interrupted(tmp_path, monkeypatch):
    root = tmp_path / "原工作区"
    database = root / "db" / "thermodensity.duckdb"
    initialize_database(database)
    history = ModelRunRepository(database)
    models = ModelService(ModelRegistry([SampleAdapter()]), DriverResolver({}), history)
    service = SimulationService(models, root)
    request = GridRequest("sample", TIME, 400, GlobalGrid(5), driver_mode="manual")
    (field,) = service.run([request], {"sample": {"flux": ManualValue(10, "sfu", TIME)}})
    output = root / "exports" / "grid-20261217-123456"
    rename = Path.rename

    def stop(path, target):
        if path.name == "summary.json.pending":
            raise OSError(errno.ENOSPC, "synthetic full disk")
        return rename(path, target)

    def synthetic_png(path, *_args, **_kwargs):
        path.write_bytes(b"synthetic placeholder for publication only")
        return []

    with monkeypatch.context() as failure:
        failure.setattr(Path, "rename", stop)
        failure.setattr(export_service, "write_png", synthetic_png)
        with pytest.raises(OSError, match="synthetic full disk"):
            export_service.GridExportService(history).export([field], output)
    (pending,) = output.glob("grid-*/summary.json.pending")
    assert len(history.get(field.run_id)["artifacts"]) == 5
    return history, root, field.run_id, pending


def test_backup_recovers_registered_summary_after_workspace_move(interrupted, tmp_path):
    history, root, run_id, pending = interrupted
    expected = pending.read_bytes()
    relative = pending.relative_to(root)
    moved = root.rename(tmp_path / "移动工作区")
    backup = tmp_path / "backup"
    assert create_backup(moved, backup, previous_root=root) == verify_backup(backup)
    assert not (moved / relative).exists()
    assert (moved / relative.with_suffix("")).read_bytes() == expected
    moved.rename(tmp_path / "offline")

    restored = tmp_path / "restored"
    restore_backup(backup, restored)
    summary = restored / relative.with_suffix("")
    assert summary.read_bytes() == expected
    # A relocated index keeps the original paths. Retry a prior publication there too.
    summary.rename(restored / relative)
    reopened = ModelRunRepository(restored / history.database_path.relative_to(root))
    reopened.recover_exports(restored / "exports")
    assert summary.read_bytes() == expected
    for artifact in reopened.get(run_id)["artifacts"]:
        path = Path(artifact["path"])
        assert path.is_relative_to(restored) and file_sha256(path) == artifact["sha256"]
    with h5netcdf.File(summary.parent / "sample.nc", "r") as nc:
        assert nc.variables["density"].shape == (1, 1, 37, 72)
    assert json.loads(expected)["runs"][0]["run_id"] == run_id


def test_recovery_keeps_anomalies_and_retries_other_bundles(interrupted, tmp_path, monkeypatch):
    history, root, run_id, pending = interrupted
    expected = pending.read_bytes()
    artifacts = history.get(run_id)["artifacts"]

    def clone(folder, *, omit=None):
        copytree(pending.parent, folder)
        history.add_artifacts(
            {
                run_id: [
                    RunArtifact(folder / Path(row["path"]).name, row["format"], row["sha256"])
                    for row in artifacts
                    if Path(row["path"]).name != omit
                ]
            }
        )
        return folder / pending.name

    exports = root / "exports"
    bad = clone(exports / "grid-bad")
    (bad.parent / "sample.csv").write_bytes(b"changed")
    incomplete = clone(exports / "grid-incomplete", omit="sample.png")
    blocked = clone(exports / "grid-blocked")
    conflict = clone(exports / "grid-conflict")
    conflict.with_suffix("").write_text("user data", "utf-8")
    outside = clone(tmp_path / "grid-external")
    linked = clone(exports / "grid-link" / "grid-bundle")
    linked.parent.parent.rename(tmp_path / "elsewhere")
    linked.parent.parent.symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    unregistered = copytree(pending.parent, exports / "grid-unknown") / pending.name
    rename = Path.rename

    def fail_one(path, target):
        if path == blocked:
            raise PermissionError("synthetic conflict")
        return rename(path, target)

    with monkeypatch.context() as failure:
        failure.setattr(Path, "rename", fail_one)
        history.recover_exports(exports)
    assert not pending.exists() and pending.with_suffix("").read_bytes() == expected
    assert blocked.read_bytes() == expected
    history.recover_exports(exports)
    assert blocked.with_suffix("").read_bytes() == expected
    for path in (bad, incomplete, outside, linked, unregistered):
        assert path.read_bytes() == expected and not path.with_suffix("").exists()
    assert conflict.with_suffix("").read_text("utf-8") == "user data"
    assert conflict.read_bytes() == expected


def test_bad_pending_hash_never_becomes_an_accepted_backup(interrupted, tmp_path):
    history, root, _, pending = interrupted
    pending.write_bytes(b"synthetic damaged summary")
    history.recover_exports(root / "exports")
    with pytest.raises(StorageError):
        create_backup(root, tmp_path / "snapshot")
    assert not (tmp_path / "snapshot").exists()
    assert pending.read_bytes() == b"synthetic damaged summary"
    assert not pending.with_suffix("").exists()
