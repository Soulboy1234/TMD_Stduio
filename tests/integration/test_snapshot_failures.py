"""Only temporary roots. Space and I/O failures use injected values or exceptions."""

import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from thermodensity.app import data_cli, simulation_cli
from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import StorageError
from thermodensity.core.files import file_sha256
from thermodensity.data.database.schema import initialize_database
from thermodensity.services import backup_service as backup


@pytest.fixture
def source(tmp_path, monkeypatch):
    root = tmp_path / "original"
    settings = AppSettings(data_root=root)
    initialize_database(settings.database_path)
    monkeypatch.setenv("THERMODENSITY_DATA_ROOT", str(root))
    monkeypatch.setattr(data_cli, "initialize_application", lambda: settings)
    return root


def test_cli_round_trip_and_verification(source, tmp_path, capsys, monkeypatch):
    snapshot = tmp_path / "snapshot"
    restored = tmp_path / "restored"
    previous = tmp_path / "before"
    assert data_cli.main(["jobs"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert data_cli.main(["retry", str(uuid4())]) == 2
    assert "No retryable" in capsys.readouterr().err
    assert data_cli.main(["backup", str(snapshot), "--previous-root", str(previous)]) == 0
    manifest = json.loads(capsys.readouterr().out)
    assert str(previous) in manifest["recorded_roots"]
    assert data_cli.main(["verify-backup", str(snapshot), "--check-external"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert data_cli.main(["restore", str(snapshot), str(restored)]) == 0
    assert json.loads(capsys.readouterr().out) == manifest
    assert (restored / "db/thermodensity.duckdb").exists()
    monkeypatch.setattr(data_cli, "initialize_application", Mock(side_effect=KeyboardInterrupt))
    assert data_cli.main(["jobs"]) == 130


def test_insufficient_space_before_copy_preserves_snapshot(source, tmp_path, monkeypatch):
    destination = tmp_path / "archive"
    backup.create_backup(source, destination)
    monkeypatch.setattr(backup, "disk_usage", lambda _: SimpleNamespace(free=0))
    copier = Mock(side_effect=AssertionError("must check space before copying"))
    monkeypatch.setattr(backup, "copy2", copier)
    for func, folder in [(backup.create_backup, source), (backup.restore_backup, destination)]:
        with pytest.raises(StorageError, match="Insufficient free space"):
            func(folder, tmp_path / "never-published")
        assert not (tmp_path / "never-published").exists()
        assert not list(tmp_path.glob(".thermodensity-snapshot-*"))
    copier.assert_not_called()
    assert backup.verify_backup(destination).files


def test_refuse_overwrite_and_bad_paths(source, tmp_path, monkeypatch):
    target = tmp_path / "target"
    with pytest.raises(StorageError, match="separate"):
        backup.create_backup(source, source / "child")
    link = tmp_path / "alias"
    link.symlink_to(target)
    with pytest.raises(StorageError, match="exists"):
        backup.create_backup(source, link)
    with pytest.raises(StorageError, match="exists"), backup._publish_to(target):
        target.write_text("concurrent creator")
    assert target.read_text() == "concurrent creator"
    with (
        pytest.raises(StorageError, match="Cannot publish"),
        backup._publish_to(tmp_path / "failure"),
    ):
        raise OSError("synthetic failure")
    raw = source / "raw"
    raw.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(StorageError, match="regular directory"):
        backup.create_backup(source, tmp_path / "unsafe")


def test_external_checks_are_read_only(tmp_path, monkeypatch):
    path = tmp_path / "external.txt"
    entry = backup.ExternalFile(path=str(path), sha256=None, role="synthetic")
    assert backup.external_status(entry) == "missing"
    path.write_bytes(b"synthetic")
    assert backup.external_status(entry) == "unknown_checksum"
    entry = entry.model_copy(update={"sha256": file_sha256(path)})
    assert backup.external_status(entry) == "verified"
    path.write_bytes(b"changed")
    assert backup.external_status(entry) == "checksum_mismatch"
    monkeypatch.setattr(backup, "file_sha256", Mock(side_effect=OSError))
    assert backup.external_status(entry) == "unreadable"


def test_set_snapshot_reference_hash_and_manifest_integrity(source, tmp_path):
    folder = source / "cache/jb2008"
    folder.mkdir(parents=True)
    path = folder / "snapshots.json"
    destination = tmp_path / "snap"
    path.write_text('[{"path":"unexpected","sha256":"0"}]')
    with pytest.raises(StorageError, match="SET snapshot manifest"):
        backup.create_backup(source, destination)
    records = []
    for name in ("SOLFSMY.TXT", "DTCFILE.TXT"):
        file = source / "raw/jb2008" / name / "temp"
        file.parent.mkdir(parents=True)
        file.write_text("synthetic " + name)
        digest = file_sha256(file)
        stored = file.rename(file.with_name(digest + ".raw"))
        records.append(dict(path=stored.relative_to(source).as_posix(), sha256=digest))
    path.write_text(json.dumps(records))
    backup.create_backup(source, destination)
    assert len(backup.verify_backup(destination).files) == 4
    stored.write_bytes(b"changed")
    with pytest.raises(StorageError, match="Recorded checksum"):
        backup.create_backup(source, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_manifest_tampering_never_restores(source, tmp_path):
    archive = tmp_path / "backup"
    backup.create_backup(source, archive)
    path = archive / "manifest.json"
    original = json.loads(path.read_text())
    external = dict(path=str(tmp_path / "other"), sha256=None, role="synthetic")
    for key, value, error in [
        ("files", [], "inventory"),
        ("database_schema", 999, "schema"),
        ("case_aliases", {"a": "b"}, "Invalid case"),
        ("case_aliases", {"a": "A"}, "Case aliases"),
        ("external_files", [external], "External file"),
        ("version", None, "declare"),
    ]:
        doc = original.copy()
        if value is None:
            del doc[key]
        else:
            doc[key] = value
        path.write_text(json.dumps(doc))
        with pytest.raises(StorageError, match=error):
            backup.restore_backup(archive, tmp_path / "blocked")
        assert not (tmp_path / "blocked").exists()
    path.write_text("{")
    with pytest.raises(StorageError, match="Cannot verify"):
        backup.verify_backup(archive)


@pytest.mark.parametrize(
    "extra,exit_code,msg",
    [
        (["--model", "a", "--model", "b"], 1, "two models"),
        (["--model-option", "other:key=value"], 1, "outside this task"),
        (
            ["--model-option", "synthetic:geomagnetic_activity=storm_interp", "--progress"],
            0,
            "synthetic warning",
        ),
        ([], 130, "interrupted"),
    ],
)
def test_grid_command_modes(tmp_path, extra, exit_code, msg, monkeypatch, capsys):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "thermodensity-grid",
            "--time",
            "2025-01-01T00:00:00Z",
            "--data-root",
            str(tmp_path),
            "--altitude",
            "400",
            "--model",
            "synthetic:manual",
            *extra,
        ],
    )

    def task(jobs, manual, *, progress):
        if progress is None:
            raise KeyboardInterrupt
        assert jobs[0].driver_interpolation == "linear"
        progress(SimpleNamespace(model="synthetic", stage="compute", completed=1, total=1))
        return SimpleNamespace(task_id="test", run=lambda: [])

    monkeypatch.setattr(
        simulation_cli.SimulationService,
        "from_config",
        lambda **kw: SimpleNamespace(create_task=task, history=None),
    )
    (tmp_path / "summary.json").write_text(json.dumps({"map_warnings": ["synthetic warning"]}))
    monkeypatch.setattr(simulation_cli.GridExportService, "export", lambda *a, **kw: tmp_path)
    assert simulation_cli.main() == exit_code
    assert msg in capsys.readouterr().err
