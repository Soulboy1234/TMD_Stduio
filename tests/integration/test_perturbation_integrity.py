"""Offline synthetic Δρ fixtures for publication, crash recovery and backup consistency."""

import errno
import json
import os
import subprocess
import sys
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import numpy as np
import pytest

from thermodensity.core.exceptions import StorageError
from thermodensity.core.files import file_sha256
from thermodensity.core.schemas import DensityField, SimulationRequest
from thermodensity.data.database.schema import initialize_database
from thermodensity.services.backup_service import create_backup, restore_backup, verify_backup
from thermodensity.services.perturbation_service import perturbation_stats
from thermodensity.services.perturbation_store import PerturbationStore
from thermodensity.services.result_purge import ResultPurger


def _field():
    request = SimulationRequest(
        model="synthetic",
        time=["2025-01-01T00:00:00Z", "2025-01-01T00:01:00Z"],
        altitude_km=400,
        latitude=0,
        longitude=0,
    )
    return DensityField(request, "1", np.array([3e-12, 5e-12]), run_id="synthetic-source")


def _delta(generation):
    return np.array([-1e-12, 1e-12]) * generation


def _save(root, generation):
    delta = _delta(generation)
    PerturbationStore(root / "perturbations").save(
        _field(),
        kind="series",
        delta=delta,
        inputs=(),
        stats=perturbation_stats(delta),
        reference_run_id=f"synthetic-quiet-{generation}",
    )


def _check(root, generation):
    loaded = PerturbationStore(root / "perturbations").load(_field(), "series")
    assert loaded.record is not None, loaded.problem
    assert loaded.record.reference_run_id == f"synthetic-quiet-{generation}"
    assert loaded.record.stats == perturbation_stats(_delta(generation))
    np.testing.assert_array_equal(loaded.record.delta, _delta(generation))


def _paths(root):
    manifest = next((root / "perturbations").glob("*.json"))
    return manifest, manifest.parent / json.loads(manifest.read_text("utf-8"))["array"]


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "source"
    initialize_database(root / "db" / "thermodensity.duckdb")
    _save(root, 1)
    return root


def test_manifest_publish_failure_preserves_prior_commit(root, monkeypatch):
    manifest, array = _paths(root)
    before = manifest.read_bytes(), array.read_bytes()
    replace = Path.replace

    def fail_publish(path, destination):
        if destination == manifest:
            raise OSError(errno.ENOSPC, "synthetic full disk")
        return replace(path, destination)

    monkeypatch.setattr(Path, "replace", fail_publish)
    with pytest.raises(OSError, match="synthetic full disk"):
        _save(root, 2)
    _check(root, 1)
    assert (manifest.read_bytes(), array.read_bytes()) == before
    assert set(manifest.parent.iterdir()) == {manifest, array}


def _interrupt(root, step):
    """Child process only. Exit without running finally or context managers."""
    replace = Path.replace

    def interrupt(path, destination):
        if step == "before-array" and destination.suffix == ".npy":
            os._exit(81)
        published = replace(path, destination)
        if step == "after-array" and destination.suffix == ".npy":
            os._exit(81)
        if step == "after-manifest" and destination.suffix == ".json":
            os._exit(81)
        return published

    Path.replace = interrupt
    _save(root, 2)


@pytest.mark.parametrize(
    "step,generation", [("before-array", 1), ("after-array", 1), ("after-manifest", 2)]
)
def test_crash_reopens_and_restores_one_complete_generation(root, tmp_path, step, generation):
    child = subprocess.run(
        [
            sys.executable,
            "-c",
            "import pathlib, runpy, sys; "
            "runpy.run_path(sys.argv[1])['_interrupt'](pathlib.Path(sys.argv[2]), sys.argv[3])",
            str(Path(__file__).resolve()),
            str(root),
            step,
        ],
        timeout=30,
    )
    assert child.returncode == 81
    _check(root, generation)
    snapshot = tmp_path / "backup"
    create_backup(root, snapshot)
    root.rename(tmp_path / "offline")
    restored = tmp_path / "restored"
    restore_backup(snapshot, restored)
    _check(restored, generation)
    assert len(list((restored / "perturbations").iterdir())) == 2


def test_legacy_pair_and_backup_remain_readable_then_upgrade_on_recompute(root, tmp_path):
    manifest, array = _paths(root)
    legacy = manifest.with_suffix(".npy")
    array.rename(legacy)
    data = json.loads(manifest.read_text("utf-8"))
    data["array"] = legacy.name
    for key in ("mean", "rms"):
        data["stats"][key] = float(np.nextafter(data["stats"][key], 1))
    manifest.write_text(json.dumps(data), "utf-8")
    assert PerturbationStore(manifest.parent).load(_field(), "series").record is not None
    create_backup(root, tmp_path / "legacy")
    restored = tmp_path / "restored"
    restore_backup(tmp_path / "legacy", restored)
    saved = PerturbationStore(restored / "perturbations").load(_field(), "series").record
    assert saved is not None and saved.stats.rms == data["stats"]["rms"]
    np.testing.assert_array_equal(saved.delta, _delta(1))
    _save(root, 2)
    _check(root, 2)
    _, second = _paths(root)
    _save(root, 3)
    _check(root, 3)
    _, third = _paths(root)
    assert len({legacy, second, third}) == 3
    assert not legacy.exists() and not second.exists()
    assert json.loads(manifest.read_text("utf-8"))["version"] == 1


def test_inconsistent_pair_rejected_even_when_outer_backup_checksums_match(root, tmp_path):
    snapshot = tmp_path / "backup"
    create_backup(root, snapshot)
    for workspace in (root, snapshot / "files"):
        _, array = _paths(workspace)
        np.save(array, _delta(2), allow_pickle=False)
    # Old backups could contain a perfectly hashed inventory of a torn record.
    outer = snapshot / "manifest.json"
    payload = json.loads(outer.read_text("utf-8"))
    for entry in payload["files"]:
        if entry["path"].endswith(".npy"):
            entry["sha256"] = file_sha256(snapshot / "files" / entry["path"])
    outer.write_text(json.dumps(payload), "utf-8")
    with pytest.raises(StorageError, match="扰动值"):
        verify_backup(snapshot)
    with pytest.raises(StorageError, match="扰动值"):
        restore_backup(snapshot, tmp_path / "restored")
    with pytest.raises(StorageError, match="扰动值"):
        create_backup(root, tmp_path / "rejected")
    assert not (tmp_path / "restored").exists() and not (tmp_path / "rejected").exists()


@pytest.mark.parametrize("fault", ["shape", "dtype", "owner", "missing", "foreign", "stats"])
def test_reject_incoherent_record_on_load_and_backup(root, tmp_path, fault):
    manifest, array = _paths(root)
    data = json.loads(manifest.read_text("utf-8"))
    if fault == "shape":
        data["shape"] = [1, 2]
    elif fault == "dtype":
        np.save(array, _delta(1).astype(np.float32), allow_pickle=False)
        data["array_sha256"] = file_sha256(array)
    elif fault == "owner":
        data["source_run_id"] = "other"
    elif fault == "missing":
        array.unlink()
    elif fault == "stats":
        data["stats"]["minimum"] = 1
    else:
        data["array"] = array.rename(array.parent / "user.npy").name
    manifest.write_text(json.dumps(data), "utf-8")
    assert PerturbationStore(manifest.parent).load(_field(), "series").problem
    with pytest.raises(StorageError, match="扰动值"):
        create_backup(root, tmp_path / "rejected")
    assert not (tmp_path / "rejected").exists()


def test_replace_and_purge_preserve_unowned_files(root):
    manifest, array = _paths(root)
    user = array.rename(array.parent / "user.npy")
    data = json.loads(manifest.read_text("utf-8"))
    data["array"] = user.name
    manifest.write_text(json.dumps(data), "utf-8")
    _save(root, 2)
    assert user.exists()
    purger = ResultPurger(root / "db" / "thermodensity.duckdb")
    purger.repository = Mock()
    purger.repository.model_file_references.return_value = ([], set())
    assert purger.candidates("model", ["synthetic-source"], Event())[0] == set(_paths(root))
    manifest.write_text(json.dumps(data), "utf-8")
    with pytest.raises(ValueError, match="文件名无效"):
        purger.candidates("model", ["synthetic-source"], Event())
    assert user.exists()


@pytest.mark.parametrize("stage", ["array", "manifest", "after-commit", "cleanup"])
def test_io_errors_never_discard_the_committed_array(root, monkeypatch, stage):
    manifest, old_array = _paths(root)
    replace, unlink = Path.replace, Path.unlink

    def partial_write(stream, *args, **kwargs):
        stream.write(b"partial array")
        raise OSError(errno.ENOSPC, "array full")

    def fail_write(path, *args, **kwargs):
        path.write_bytes(b"{")
        raise OSError(errno.ENOSPC, "manifest full")

    def fail_after_commit(path, destination):
        published = replace(path, destination)
        if destination == manifest:
            raise OSError(errno.EIO, "failure after commit")
        return published

    def fail_cleanup(path, *args, **kwargs):
        if path == old_array:
            raise PermissionError("synthetic read-only directory")
        return unlink(path, *args, **kwargs)

    if stage == "array":
        monkeypatch.setattr(np, "save", partial_write)
    elif stage == "manifest":
        monkeypatch.setattr(Path, "write_text", fail_write)
    elif stage == "after-commit":
        monkeypatch.setattr(Path, "replace", fail_after_commit)
    else:
        monkeypatch.setattr(Path, "unlink", fail_cleanup)
    if stage == "cleanup":
        _save(root, 2)
    else:
        with pytest.raises(OSError):
            _save(root, 2)
    _check(root, 1 if stage in ("array", "manifest") else 2)
    assert old_array.exists()


def test_cleanup_never_removes_unverified_prior_bytes(root):
    _, old_array = _paths(root)
    old_array.write_bytes(b"unknown file")
    _save(root, 2)
    _check(root, 2)
    assert old_array.read_bytes() == b"unknown file"


def test_reading_record_from_backup_does_not_change_inventory(root, tmp_path):
    snapshot = tmp_path / "snapshot"
    before = create_backup(root, snapshot)
    _check(snapshot / "files", 1)
    assert verify_backup(snapshot) == before
