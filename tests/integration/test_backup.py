"""Restore from the backup alone and reject damaged or incomplete snapshots."""

import errno
import json
from pathlib import Path
from threading import Event

import numpy as np
import pytest
from test_grid_tasks import SampleAdapter

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import StorageError
from thermodensity.core.files import file_sha256
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.result import result_hash
from thermodensity.core.schemas import DensityField, SimulationRequest
from thermodensity.data.database.migrations import MIGRATIONS
from thermodensity.data.database.schema import connect, initialize_database
from thermodensity.data.repositories.model_runs import ModelRunRepository
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.registry import ModelRegistry
from thermodensity.services.backup_service import create_backup, restore_backup, verify_backup
from thermodensity.services.desktop_workspace import DesktopWorkspace
from thermodensity.services.history_service import HistoryService
from thermodensity.services.manual_drivers import load_manual_drivers
from thermodensity.services.model_service import ModelService
from thermodensity.services.perturbation_service import perturbation_stats
from thermodensity.services.perturbation_store import PerturbationStore
from thermodensity.services.simulation_service import SimulationService


@pytest.mark.native_model
def test_restore_reopens_history_with_external_manual_file_missing(tmp_path: Path) -> None:
    original = tmp_path / "source"
    manual_file = tmp_path / "manual.json"
    stamp = "2025-01-01T12:00:00Z"
    manual_file.write_text(
        json.dumps(
            {
                "nrlmsis21": {
                    "F10.7": {"values": 150, "unit": "sfu", "time_tags": "2024-12-31T00:00:00Z"},
                    "F10.7_81d": {
                        "values": 150,
                        "unit": "sfu",
                        "time_tags": "2025-01-01T00:00:00Z",
                    },
                    "Ap": {"values": 8, "unit": "index", "time_tags": "2025-01-01T00:00:00Z"},
                }
            }
        ),
        encoding="utf-8",
    )
    service = SimulationService.from_config(data_root=original)
    request = GridRequest(
        "nrlmsis21",
        stamp,
        400,
        GlobalGrid(5),
        driver_mode="manual",
        model_options={"geomagnetic_activity": "daily"},
    )
    (field,) = service.run([request], load_manual_drivers(manual_file))
    assert field.run_id is not None
    backup = tmp_path / "backup"
    create_backup(original, backup)
    original.rename(tmp_path / "original-offline")
    manual_file.rename(tmp_path / "manual-offline.json")

    restored = tmp_path / "restored"
    manifest = verify_backup(backup)
    assert manifest.external_files[0].path == str(manual_file)
    restore_backup(backup, restored)
    reopened = SimulationService.from_config(data_root=restored)
    history = HistoryService(reopened.history, reopened.cache)
    result = history.open_result(field.run_id)
    assert result_hash(result) == result_hash(field)
    row = history.details(field.run_id)
    assert Path(row["output_path"]).is_relative_to(restored)
    assert file_sha256(Path(row["output_path"])) == row["output_sha256"]
    assert row["request"]["manual_source"]["path"] == str(manual_file)
    with pytest.raises(ValueError, match="Manual 驱动文件缺失"):
        history.prepare_rerun([field.run_id])

    with pytest.raises(StorageError, match="already exists"):
        restore_backup(backup, restored)
    cache = next((backup / "files" / "cache" / "model_results").glob("*.npz"))
    before = cache.read_bytes()
    cache.unlink()
    with pytest.raises(StorageError, match="inventory"):
        restore_backup(backup, tmp_path / "missing-file")
    cache.write_bytes(before[:-1] + bytes([before[-1] ^ 1]))
    with pytest.raises(StorageError, match="checksum"):
        restore_backup(backup, tmp_path / "tampered")
    assert not (tmp_path / "tampered").exists()


def test_old_schema_and_out_of_space(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "older"
    path = root / "db" / "thermodensity.duckdb"
    path.parent.mkdir(parents=True)
    with connect(path, select_schema=False) as conn:
        conn.execute("CREATE SCHEMA thermodensity; SET schema='thermodensity'")
        conn.execute("CREATE TABLE schema_migrations(version INTEGER, applied_at_utc TIMESTAMPTZ)")
        conn.execute(MIGRATIONS[0])
        conn.execute("INSERT INTO schema_migrations VALUES (1, current_timestamp)")

    destination = tmp_path / "snapshot"
    create_backup(root, destination)
    assert verify_backup(destination).database_schema == 1
    restored = tmp_path / "new"
    restore_backup(destination, restored)
    with connect(restored / "db" / path.name) as conn:
        assert conn.execute("SELECT max(version) FROM schema_migrations").fetchone() == (
            len(MIGRATIONS),
        )

    def out_of_space(*args: object, **kwargs: object) -> None:
        raise OSError(errno.ENOSPC, "fixture disk full")

    monkeypatch.setattr("thermodensity.services.backup_service.copy2", out_of_space)
    with pytest.raises(StorageError, match="disk full"):
        create_backup(root, tmp_path / "failed")
    assert not (tmp_path / "failed").exists()
    assert not list(tmp_path.glob(".thermodensity-snapshot-*"))


def test_backup_uses_filesystem_spelling_for_ap_paths(tmp_path: Path) -> None:
    from thermodensity.core.config import AppSettings
    from thermodensity.data.database.schema import initialize_database

    root = tmp_path / "source"
    database = AppSettings(data_root=root).database_path
    initialize_database(database)
    (root / "raw/gfz/Ap").mkdir(parents=True)
    observed = root / "raw/gfz/ap/source.raw"
    observed.parent.mkdir(exist_ok=True)
    observed.write_bytes(b"synthetic response")
    checksum = file_sha256(observed)
    with connect(database) as connection:
        connection.execute(
            "INSERT INTO raw_files VALUES (?, ?, ?, ?, ?, NULL, NULL, NULL, current_timestamp)",
            [
                "synthetic",
                checksum,
                observed.stat().st_size,
                "https://fixture.invalid/synthetic",
                "raw/gfz/ap/source.raw",
            ],
        )
    destination = tmp_path / "backup"
    manifest = create_backup(root, destination)
    if (root / "raw/gfz/Ap/source.raw").is_file():
        assert manifest.case_aliases == {"raw/gfz/ap/source.raw": "raw/gfz/Ap/source.raw"}
    restored = tmp_path / "restored"
    restore_backup(destination, restored)
    assert file_sha256(restored / "raw/gfz/ap/source.raw") == checksum


def test_backup_recovers_committed_wal_and_rejects_unpublished_snapshot(tmp_path: Path) -> None:
    import subprocess
    import sys

    from thermodensity.core.config import AppSettings
    from thermodensity.data.database.schema import initialize_database

    root = tmp_path / "root"
    database = AppSettings(data_root=root).database_path
    initialize_database(database)
    writer = """
import os
import sys
import duckdb
connection = duckdb.connect(sys.argv[1])
connection.execute("SET schema='thermodensity'")
connection.execute("INSERT INTO app_settings VALUES ('wal-fixture', 'true', current_timestamp)")
os._exit(0)
"""
    subprocess.run([sys.executable, "-c", writer, str(database)], timeout=20, check=True)
    assert database.with_suffix(".duckdb.wal").is_file()

    aborted = tmp_path / "aborted"
    stopper = """
import os
import sys
from pathlib import Path
from threading import Event
from thermodensity.services import backup_service
original_copy = backup_service.copy2
def crash(source, target):
    original_copy(source, target)
    os._exit(37)
backup_service.copy2 = crash
backup_service.create_backup(Path(sys.argv[1]), Path(sys.argv[2]))
"""
    failed = subprocess.run(
        [sys.executable, "-c", stopper, str(root), str(aborted)], timeout=20, check=False
    )
    assert failed.returncode == 37 and not aborted.exists()
    (stage,) = tmp_path.glob(".thermodensity-snapshot-*/snapshot")
    with pytest.raises(StorageError, match="manifest"):
        verify_backup(stage)

    destination = tmp_path / "complete"
    restored = tmp_path / "restored"
    create_backup(root, destination)
    restore_backup(destination, restored)
    with connect(AppSettings(data_root=restored).database_path) as conn:
        assert conn.execute(
            "SELECT value FROM app_settings WHERE key = 'wal-fixture'"
        ).fetchone() == ("true",)


@pytest.mark.parametrize("old_artifact", ["present", "missing"])
def test_recomputed_cache_keeps_old_identity_and_restores_new_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, old_artifact: str
) -> None:
    root = tmp_path / "source"
    database = root / "db" / "thermodensity.duckdb"
    initialize_database(database)
    service = SimulationService(
        ModelService(
            ModelRegistry([SampleAdapter()]),
            DriverResolver({}),
            ModelRunRepository(database),
        ),
        root,
    )
    request = GridRequest(
        "sample", "2025-01-01T12:00:00Z", 400, GlobalGrid(5), driver_mode="manual"
    )
    manual = {"sample": {"flux": ManualValue(10, "sfu", "2025-01-01T12:00:00Z")}}
    (original,) = service.run([request], manual)
    before = service.history.get(original.run_id)
    old_path = Path(before["output_path"])
    assert old_path.is_file()

    if old_artifact == "missing":
        old_path.unlink()
    else:
        monkeypatch.setattr(service.history, "cache_origin", lambda run_id: None)

    (replacement,) = service.run([request], manual)
    old = service.history.get(original.run_id)
    new = service.history.get(replacement.run_id)
    new_path = Path(new["output_path"])
    assert new_path != old_path and new_path.is_file()
    assert old["output_path"] == before["output_path"]
    assert old["output_sha256"] == before["output_sha256"]
    assert old["run_id"] == before["run_id"]
    assert new["status"] == "success" and new["output_availability"] == "available"
    history = HistoryService(service.history, service.cache)
    if old_artifact == "present":
        assert old_path.is_file() and old["output_availability"] == "available"
        history.open_result(original.run_id)
    else:
        assert old["output_availability"] == "missing"
        assert old["output_missing_at_utc"] is not None
        with pytest.raises(ValueError, match="字节无法恢复"):
            history.open_result(original.run_id)

    backup = tmp_path / f"backup-{old_artifact}"
    restored = tmp_path / f"restored-{old_artifact}"
    create_backup(root, backup)
    restore_backup(backup, restored)
    reopened = SimulationService.from_config(data_root=restored)
    restored_new = reopened.history.get(replacement.run_id)
    assert Path(restored_new["output_path"]).is_relative_to(restored)
    HistoryService(reopened.history, reopened.cache).open_result(replacement.run_id)


def test_backup_restores_published_orbits_and_perturbations(tmp_path, orbit_request):
    """Reopen a synthetic trajectory and a signed density delta without the original root."""
    root, snapshot, restored = tmp_path / "data", tmp_path / "snapshot", tmp_path / "restored"
    workspace = DesktopWorkspace.open(AppSettings(data_root=root))
    try:
        payload = orbit_request.model_dump(mode="json")
        payload.update(end="2025-01-01T00:02:00Z", output_step_s=60)
        run = workspace.orbit.run(payload, Event(), lambda _: None)
    finally:
        workspace.close()
    request = SimulationRequest(
        model="synthetic",
        time=["2025-01-01T00:00:00Z", "2025-01-01T00:01:00Z"],
        altitude_km=400,
        latitude=0,
        longitude=0,
    )
    field = DensityField(request, "1", np.array([3e-12, 5e-12]), run_id="synthetic-source")
    delta = np.array([-1e-12, 1e-12])
    PerturbationStore(root / "perturbations").save(
        field,
        kind="series",
        delta=delta,
        inputs=(),
        stats=perturbation_stats(delta),
        reference_run_id="synthetic-quiet",
    )
    pending = root / "orbits" / ".unfinished.partial"
    pending.mkdir()
    (pending / "trajectory.nc").touch()
    (root / "perturbations" / "pending.npy.tmp").touch()
    create_backup(root, snapshot)
    root.rename(tmp_path / "offline")
    restore_backup(snapshot, restored)
    assert not (restored / "orbits" / pending.name).exists()
    assert not (restored / "perturbations" / "pending.npy.tmp").exists()
    reopened = DesktopWorkspace.open(AppSettings(data_root=restored))
    try:
        assert reopened.orbit.store.manifest(run["run_id"])["sha256"] == run["manifest"]["sha256"]
    finally:
        reopened.close()
    loaded = PerturbationStore(restored / "perturbations").load(field, "series")
    assert loaded.record is not None and loaded.record.reference_run_id == "synthetic-quiet"
    np.testing.assert_array_equal(loaded.record.delta, delta)


def test_backup_preserves_trash_and_purge_boundaries(tmp_path, orbit_request):
    """Only the recoverable synthetic orbit should be restorable from the snapshot."""
    root, snapshot, restored = tmp_path / "source", tmp_path / "backup", tmp_path / "restored"
    workspace = DesktopWorkspace.open(AppSettings(data_root=root))
    try:
        payload = orbit_request.model_dump(mode="json")
        payload.update(end="2025-01-01T00:02:00Z", output_step_s=60)
        orbit = workspace.orbit.run(payload, Event(), lambda _: None)
        retained = orbit["run_id"]
        purged = workspace.orbit.run(payload, Event(), lambda _: None)["run_id"]
        workspace.results.trash("orbit", [retained, purged])
        workspace.results.purge("orbit", [purged], Event())
    finally:
        workspace.close()
    create_backup(root, snapshot)
    root.rename(tmp_path / "offline")
    restore_backup(snapshot, restored)
    reopened = DesktopWorkspace.open(AppSettings(data_root=restored))
    try:
        assert reopened.orbit.history()["runs"] == []
        with pytest.raises(ValueError, match="彻底删除"):
            reopened.results.restore("orbit", [retained, purged])
        assert [row["run_id"] for row in reopened.results.list_trash()] == [retained]
        assert reopened.results.restore("orbit", [retained])["restored"] == [retained]
        assert [row["run_id"] for row in reopened.orbit.history()["runs"]] == [retained]
        assert reopened.orbit.store.manifest(retained)["sha256"] == orbit["manifest"]["sha256"]
    finally:
        reopened.close()


def test_backup_restores_verified_orbit_inputs_only(tmp_path):
    from thermodensity.services.orbit_assets import OrbitAssets

    root, snapshot, restored = tmp_path / "source", tmp_path / "backup", tmp_path / "restored"
    initialize_database(root / "db/thermodensity.duckdb")
    assets = OrbitAssets(root)
    data = b"time_utc,density_kg_m3\n2025-01-01T00:00:00Z,4e-12\n2025-01-01T00:01:00Z,5e-12\n"
    key = assets.put(data)
    fit = assets.remember_fit(
        {
            "reference": {"satellite": "synthetic"},
            "fit": {"scale": 1.2, "end": "2025-01-01T00:01:00Z"},
        }
    )
    pending = assets.chunk({"content_base64": "YQ==", "offset": 0})
    (assets.root / "pending.tmp").touch()
    create_backup(root, snapshot)
    restore_backup(snapshot, restored)
    copy = OrbitAssets(restored)
    assert {p.name for p in copy.root.iterdir()} == {key, fit, f"fit-{fit}.json"}
    assert copy.read(key) == data
    assert copy.fits() == assets.fits()
    assert copy.read(fit) == assets.read(fit)
    assert assets.finish(pending["upload"], 1) == b"a"
    (assets.root / key).write_bytes(b"damaged fixture")
    with pytest.raises(StorageError, match="checksum"):
        create_backup(root, tmp_path / "corrupt")
