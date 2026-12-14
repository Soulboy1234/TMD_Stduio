import json
import os
import subprocess
import sys
from pathlib import Path

from thermodensity import APP_NAME, __version__

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_module_prints_version_without_touching_storage(tmp_path: Path) -> None:
    data_root = tmp_path / "unused"
    result = subprocess.run(
        [sys.executable, "-m", "thermodensity", "--version"],
        cwd=tmp_path,
        env={**os.environ, "THERMODENSITY_DATA_ROOT": str(data_root)},
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )

    assert result.stdout.strip() == f"{APP_NAME} {__version__}"
    assert not data_root.exists()


def test_invalid_settings_reported_before_desktop_start(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "thermodensity"],
        cwd=tmp_path,
        env={
            **os.environ,
            "THERMODENSITY_DATA_ROOT": str(tmp_path / "unused"),
            "THERMODENSITY_LOG_LEVEL": "INVALID",
        },
        capture_output=True,
        text=True,
        timeout=15,
    )

    assert result.returncode == 1
    assert "THERMODENSITY_LOG_LEVEL" in result.stderr
    assert "Traceback" not in result.stderr
    assert not (tmp_path / "unused").exists()


def test_database_script_reports_success_and_failure(tmp_path: Path) -> None:
    data_root = tmp_path / "workspace"
    environment = {**os.environ, "THERMODENSITY_DATA_ROOT": str(data_root)}
    command = [sys.executable, str(PROJECT_ROOT / "scripts" / "init_database.py")]

    result = subprocess.run(
        command, cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=15
    )
    database_path = data_root / "db" / "thermodensity.duckdb"
    assert result.returncode == 0, result.stderr
    assert database_path.is_file()
    assert str(database_path) in result.stdout
    assert {path.name for path in data_root.iterdir()} == {
        ".thermodensity.lock",
        "raw",
        "processed",
        "db",
        "cache",
        "exports",
        "logs",
    }

    database_path.write_bytes(b"invalid local database")
    result = subprocess.run(
        command, cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=15
    )

    assert result.returncode == 1
    assert "DuckDB" in result.stderr
    assert "Traceback" not in result.stderr
    assert "Traceback" in (data_root / "logs" / "error.log").read_text()


def test_database_script_preserves_file_blocking_data_directory(tmp_path: Path) -> None:
    raw_path = tmp_path / "raw"
    raw_path.write_text("existing contents")

    result = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "scripts" / "init_database.py")],
        cwd=tmp_path,
        env={**os.environ, "THERMODENSITY_DATA_ROOT": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=15,
    )

    assert result.returncode == 1
    assert "Cannot prepare local data directories" in result.stderr
    assert raw_path.read_text() == "existing contents"
    assert "Traceback" in (tmp_path / "logs" / "error.log").read_text()


def test_console_acceptance_cleanup_preserves_workdir(tmp_path: Path) -> None:
    parent = tmp_path / "existing"
    parent.mkdir()
    sentinel = parent / "preferences.json"
    sentinel.write_text("{}", encoding="utf-8")
    report = tmp_path / "report.json"
    subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "scripts/acceptance/verify_web_console.py"),
            "--workdir",
            str(parent),
            "--clean",
            "--json",
            str(report),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert sentinel.read_text(encoding="utf-8") == "{}"
    assert list(parent.iterdir()) == [sentinel]
    scratch = Path(json.loads(report.read_text(encoding="utf-8"))["synthetic_root"]).parent
    assert scratch.parent == parent and not scratch.exists()
