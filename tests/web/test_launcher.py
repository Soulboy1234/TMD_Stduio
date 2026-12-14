"""Launcher, version command and Windows shortcut generation."""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

import pytest

from thermodensity import APP_NAME, __version__
from thermodensity.app import lifecycle
from thermodensity.web import runtime

PROJECT_ROOT = Path(__file__).resolve().parents[2]
URL_PATTERN = re.compile(r"http://127\.0\.0\.1:\d+/")


def run_module(*args: str, env: dict[str, str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "thermodensity", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def clean_environment(**overrides: str) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key != "THERMODENSITY_DATA_ROOT"}
    env.update(overrides)
    env["PYTHONIOENCODING"] = "utf-8"
    return env


@pytest.fixture
def console_process(tmp_path: Path):
    processes: list[subprocess.Popen[str]] = []

    def start(*args: str, prefs: Path | None = None) -> tuple[subprocess.Popen[str], str]:
        environment = clean_environment(
            THERMODENSITY_DATA_ROOT=str(tmp_path / "console-root"),
            THERMODENSITY_PREFERENCES=str(prefs or tmp_path / "preferences.json"),
            THERMODENSITY_RUNTIME=str(tmp_path / "runtime.json"),
        )
        process = subprocess.Popen(
            [sys.executable, "-m", "thermodensity", "--no-browser", *args],
            cwd=tmp_path,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        processes.append(process)
        assert process.stdout is not None
        url = ""
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and not url:
            line = process.stdout.readline()
            if not line:
                break
            match = URL_PATTERN.search(line)
            if match:
                url = match.group(0)
        assert url, "console did not print a URL"
        return process, url

    yield start
    for process in processes:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)


def stop(url: str) -> None:
    request = Request(
        url + "api/shutdown",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=15) as response:
        assert response.status == 200


def test_version_command_prints_without_touching_storage(tmp_path: Path) -> None:
    data_root = tmp_path / "unused"
    result = run_module(
        "--version",
        env=clean_environment(THERMODENSITY_DATA_ROOT=str(data_root)),
        cwd=tmp_path,
    )
    assert result.returncode == 0
    assert result.stdout.strip() == f"{APP_NAME} {__version__}"
    assert not data_root.exists()


def test_background_launcher_does_not_import_the_console(tmp_path: Path) -> None:
    # The launcher only manages the child process, including on a second double click.
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
from thermodensity.app import lifecycle, main
lifecycle.start = lambda args, settings, open_browser: 0
assert main.main(["--start", "--no-browser"]) == 0
assert not {"numpy", "duckdb", "thermodensity.web.server"} & sys.modules.keys()
""",
        ],
        cwd=tmp_path,
        env=launcher_environment(tmp_path),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


def test_invalid_settings_block_startup(tmp_path: Path) -> None:
    result = run_module(
        env=clean_environment(
            THERMODENSITY_DATA_ROOT=str(tmp_path / "unused"),
            THERMODENSITY_LOG_LEVEL="INVALID",
        ),
        cwd=tmp_path,
    )
    assert result.returncode == 1
    assert "THERMODENSITY_LOG_LEVEL" in result.stderr
    assert "Traceback" not in result.stderr
    assert not (tmp_path / "unused").exists()


def test_console_starts_serves_and_stops(console_process, tmp_path: Path) -> None:
    process, url = console_process("--port", "0")
    with urlopen(url + "api/bootstrap", timeout=15) as response:
        bootstrap = json.loads(response.read())
    assert bootstrap["version"] == __version__
    assert bootstrap["app_name"] == APP_NAME
    assert bootstrap["data_root"] == str((tmp_path / "console-root").resolve())

    stop(url)
    assert process.wait(timeout=20) == 0
    log = (tmp_path / "console-root" / "logs" / "app.log").read_text()
    assert "Console opened" in log


def test_console_reuses_the_saved_data_root(console_process, tmp_path: Path) -> None:
    saved = tmp_path / "saved-root"
    saved.mkdir()
    prefs = tmp_path / "saved-preferences.json"
    prefs.write_text(json.dumps({"data_root": str(saved)}), encoding="utf-8")

    environment = clean_environment(THERMODENSITY_PREFERENCES=str(prefs))
    environment.pop("THERMODENSITY_DATA_ROOT", None)
    environment["THERMODENSITY_RUNTIME"] = str(tmp_path / "runtime.json")
    process = subprocess.Popen(
        [sys.executable, "-m", "thermodensity", "--no-browser", "--port", "0"],
        cwd=tmp_path,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    try:
        assert process.stdout is not None
        url = ""
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and not url:
            line = process.stdout.readline()
            if not line:
                break
            match = URL_PATTERN.search(line)
            if match:
                url = match.group(0)
        assert url
        with urlopen(url + "api/bootstrap", timeout=15) as response:
            bootstrap = json.loads(response.read())
        assert bootstrap["data_root"] == str(saved.resolve())
        assert bootstrap["pinned"] is False
        assert json.loads(prefs.read_text())["data_root"] == "saved-root"
        stop(url)
        assert process.wait(timeout=20) == 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)


def test_windows_shortcut_dry_run_and_platform_guard(tmp_path: Path) -> None:
    script = PROJECT_ROOT / "scripts" / "create_windows_shortcut.py"
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--dry-run",
            "--project-root",
            str(tmp_path),
            "--location",
            "desktop",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    spec = json.loads(result.stdout)
    target = Path(spec["target"])
    assert target.name == "pythonw.exe"
    assert target.parent.name == "Scripts"
    assert spec["arguments"] == "-m thermodensity"
    assert Path(spec["working_directory"]) == tmp_path
    assert spec["location"] == "desktop"

    if sys.platform == "win32":
        pytest.skip("The platform guard only applies outside Windows")
    blocked = subprocess.run(
        [sys.executable, str(script), "--project-root", str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert blocked.returncode != 0
    assert "Windows" in blocked.stderr


def test_root_start_and_stop_scripts() -> None:
    """The repository root carries one start and one stop script per platform."""
    for name in ("start-macos.command", "stop-macos.command"):
        path = PROJECT_ROOT / name
        text = path.read_text(encoding="utf-8")
        flag = "--start" if name.startswith("start") else "--stop"
        assert f"-m thermodensity {flag}" in text
        assert ".venv/bin/python" in text
        assert "PYTHONPATH" in text
        assert os.access(path, os.X_OK), f"{name} is not executable"

    for name in ("start-windows.cmd", "stop-windows.cmd"):
        raw = (PROJECT_ROOT / name).read_bytes()
        text = raw.decode("ascii")
        flag = "--start" if name.startswith("start") else "--stop"
        assert f"-m thermodensity {flag}" in text
        assert ".venv\\Scripts\\python.exe" in text
        assert "PYTHONPATH" in text
        assert b"\r\n" in raw and raw.count(b"\n") == raw.count(b"\r\n")


def test_status_and_stop_without_a_console(tmp_path: Path) -> None:
    environment = clean_environment(
        THERMODENSITY_RUNTIME=str(tmp_path / "runtime.json"),
        THERMODENSITY_PREFERENCES=str(tmp_path / "preferences.json"),
    )
    idle = run_module("--status", env=environment, cwd=tmp_path)
    assert idle.returncode == 1
    assert json.loads(idle.stdout)["running"] is False

    stopped = run_module("--stop", env=environment, cwd=tmp_path)
    assert stopped.returncode == 0
    assert "未在运行" in stopped.stdout


def test_background_start_reuses_then_stops(tmp_path: Path) -> None:
    environment = clean_environment(
        THERMODENSITY_DATA_ROOT=str(tmp_path / "bg-root"),
        THERMODENSITY_PREFERENCES=str(tmp_path / "preferences.json"),
        THERMODENSITY_RUNTIME=str(tmp_path / "runtime.json"),
    )
    first = run_module("--start", "--no-browser", "--port", "0", env=environment, cwd=tmp_path)
    assert first.returncode == 0, first.stdout + first.stderr
    record = json.loads((tmp_path / "runtime.json").read_text())
    assert record["pid"] > 0
    assert record["url"].startswith("http://127.0.0.1:")
    assert record["data_root"] == "bg-root"
    assert len(record["installation_id"]) == 64
    assert "installation_root" not in record
    assert str(tmp_path) not in (tmp_path / "runtime.json").read_text()

    try:
        status = run_module("--status", env=environment, cwd=tmp_path)
        assert status.returncode == 0
        payload = json.loads(status.stdout)
        assert payload["running"] is True and payload["pid"] == record["pid"]

        again = run_module("--start", "--no-browser", env=environment, cwd=tmp_path)
        assert again.returncode == 0
        assert "已在运行" in again.stdout
        assert json.loads((tmp_path / "runtime.json").read_text())["pid"] == record["pid"]
    finally:
        stopped = run_module("--stop", env=environment, cwd=tmp_path)
    assert stopped.returncode == 0
    assert "已停止" in stopped.stdout
    assert not (tmp_path / "runtime.json").exists()
    assert run_module("--status", env=environment, cwd=tmp_path).returncode == 1


def test_start_does_not_reuse_console_from_another_installation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    foreign = runtime.RuntimeState(
        pid=123,
        url="http://127.0.0.1:8765/",
        port=8765,
        data_root="foreign-data",
        started_at="2026-12-07T00:00:00+00:00",
        installation_id="another-copy",
    )
    closed: list[runtime.RuntimeState] = []

    def close(state: runtime.RuntimeState, timeout: float) -> bool:
        closed.append(state)
        return True

    monkeypatch.setattr(lifecycle, "_candidates", lambda: [foreign])
    monkeypatch.setattr(lifecycle, "_close", close)

    assert lifecycle._reuse() is None
    assert closed == [foreign]


def launcher_environment(tmp_path: Path) -> dict[str, str]:
    """Environment shared by a console and the launcher that must find it."""
    return clean_environment(
        THERMODENSITY_DATA_ROOT=str(tmp_path / "console-root"),
        THERMODENSITY_PREFERENCES=str(tmp_path / "preferences.json"),
        THERMODENSITY_RUNTIME=str(tmp_path / "runtime.json"),
    )


def test_stop_closes_instances_after_the_record_is_lost(console_process, tmp_path: Path) -> None:
    """A console stays addressable through its instance entry when runtime.json is gone."""
    process, _ = console_process("--port", "0")
    runtime = tmp_path / "runtime.json"
    assert runtime.exists()
    assert list((tmp_path / "instances").glob("*.json"))
    runtime.unlink()  # overwritten by another start, or deleted by hand

    stopped = run_module("--stop", env=launcher_environment(tmp_path), cwd=tmp_path)
    assert stopped.returncode == 0, stopped.stdout + stopped.stderr
    assert "已停止" in stopped.stdout
    assert process.wait(timeout=20) == 0
    assert not list((tmp_path / "instances").glob("*.json"))


def test_stop_closes_every_instance_and_reports_the_count(console_process, tmp_path: Path) -> None:
    """Two consoles (a second one started before the first was closed) both stop."""
    first, _ = console_process("--port", "0")
    second, _ = console_process("--port", "0")
    assert len(list((tmp_path / "instances").glob("*.json"))) == 2

    stopped = run_module("--stop", env=launcher_environment(tmp_path), cwd=tmp_path)
    assert stopped.returncode == 0, stopped.stdout + stopped.stderr
    assert "2 个控制台实例" in stopped.stdout
    assert first.wait(timeout=20) == 0
    assert second.wait(timeout=20) == 0
    assert not (tmp_path / "runtime.json").exists()


def test_start_adopts_a_console_whose_record_was_lost(console_process, tmp_path: Path) -> None:
    """--start reuses the running console instead of leaving it orphaned by a new one."""
    process, url = console_process("--port", "0")
    runtime = tmp_path / "runtime.json"
    runtime.unlink()
    environment = launcher_environment(tmp_path)
    try:
        status = run_module("--status", env=environment, cwd=tmp_path)
        assert status.returncode == 0, status.stdout + status.stderr
        payload = json.loads(status.stdout)
        assert payload["running"] is True and payload["pid"] == process.pid

        started = run_module("--start", "--no-browser", env=environment, cwd=tmp_path)
        assert started.returncode == 0, started.stdout + started.stderr
        assert "已在运行" in started.stdout
        assert url in started.stdout
        assert json.loads(runtime.read_text())["pid"] == process.pid
        assert len(list((tmp_path / "instances").glob("*.json"))) == 1
    finally:
        run_module("--stop", env=environment, cwd=tmp_path)
    assert process.wait(timeout=20) == 0


def test_stale_runtime_record_is_replaced(tmp_path: Path) -> None:
    """A crashed console leaves a record behind; --start must not trust it."""
    runtime = tmp_path / "runtime.json"
    runtime.write_text(
        json.dumps(
            {
                "pid": 999_999,
                "url": "http://127.0.0.1:9/",
                "port": 9,
                "data_root": str(tmp_path / "stale-root"),
                "started_at": "2026-01-01T00:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )
    environment = clean_environment(
        THERMODENSITY_DATA_ROOT=str(tmp_path / "fresh-root"),
        THERMODENSITY_PREFERENCES=str(tmp_path / "preferences.json"),
        THERMODENSITY_RUNTIME=str(runtime),
    )
    started = run_module("--start", "--no-browser", "--port", "0", env=environment, cwd=tmp_path)
    assert started.returncode == 0, started.stdout + started.stderr
    assert "已启动" in started.stdout
    try:
        record = json.loads(runtime.read_text())
        assert record["pid"] != 999_999
        assert record["data_root"] == "fresh-root"
    finally:
        run_module("--stop", env=environment, cwd=tmp_path)


def test_explicit_data_root_does_not_replace_the_saved_default(
    console_process, tmp_path: Path
) -> None:
    """A one-off --data-root keeps the remembered root intact for the next run."""
    prefs = tmp_path / "kept-preferences.json"
    scratch = tmp_path / "scratch-root"
    process, url = console_process("--port", "0", "--data-root", str(scratch), prefs=prefs)
    with urlopen(url + "api/bootstrap", timeout=15) as response:
        bootstrap = json.loads(response.read())
    assert bootstrap["data_root"] == str(scratch.resolve())
    stop(url)
    assert process.wait(timeout=20) == 0
    assert not prefs.exists() or "scratch-root" not in prefs.read_text()
