"""Process, browser, signal and Windows calls are mocked, never touch a live console."""

import ctypes
import json
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from thermodensity.app import lifecycle, main
from thermodensity.core.config import AppSettings
from thermodensity.services.desktop_workspace import DesktopWorkspace
from thermodensity.web import runtime, state

URL = "http://127.0.0.1:1234/"
PID = 123456789


@pytest.fixture
def instance(tmp_path, monkeypatch):
    monkeypatch.setenv(runtime.RUNTIME_ENV, str(tmp_path / "runtime.json"))
    return runtime.RuntimeState.create(PID, URL, 1234, tmp_path)


def test_record_integrity_and_dead_instances(instance, tmp_path, monkeypatch):
    runtime.write(instance)
    assert runtime.read() == instance
    directory = runtime.instances_dir()
    directory.mkdir(exist_ok=True, parents=True)
    for i, bad in enumerate(["{", "[]", '{"pid":"bad"}']):
        (directory / f"{i}.json").write_text(bad)
    runtime.write(instance, directory / "dead.json")
    monkeypatch.setattr(runtime, "process_alive", lambda _: False)
    assert runtime.instances() == []
    assert not list(directory.glob("*.json"))
    assert runtime.wait_until_ready(PID) is None
    assert runtime.wait_until_ready(None, 0) is None
    runtime._unlink(directory)
    runtime._unlink(directory / "absent")
    assert directory.exists()
    monkeypatch.setattr(
        runtime, "instances_dir", Mock(return_value=Mock(glob=Mock(side_effect=OSError)))
    )
    assert runtime.instances() == []


def test_platform_record_fallbacks(tmp_path, monkeypatch):
    monkeypatch.delenv(runtime.RUNTIME_ENV, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    for platform, directory in [
        ("win32", "ThermoDensity Studio"),
        ("linux", "thermodensity-studio"),
    ]:
        monkeypatch.setattr(runtime, "sys", SimpleNamespace(platform=platform))
        assert runtime.default_runtime_path() == tmp_path / directory / "runtime.json"


def test_pid_probes_and_timeout(monkeypatch):
    os_mock = Mock(name="synthetic_os")
    os_mock.name = "posix"
    monkeypatch.setattr(runtime, "os", os_mock)
    os_mock.kill.side_effect = [PermissionError, OSError, ProcessLookupError, None]
    assert not runtime.process_alive(0)
    assert [runtime.process_alive(PID) for _ in range(4)] == [True, False, False, True]
    os_mock.kill.side_effect = None
    assert not runtime._wait_gone(PID, 0)
    os_mock.kill.side_effect = [None, ProcessLookupError]
    monkeypatch.setattr(runtime, "time", Mock(monotonic=Mock(return_value=1)))
    assert runtime._wait_gone(PID, 2)
    runtime.time.sleep.assert_called_once()
    monkeypatch.setattr(runtime, "probe", Mock(side_effect=[{}, None]))
    assert runtime.wait_until_unreachable(URL)
    runtime.time.monotonic.side_effect = [0, 1]
    runtime.probe.side_effect = [{}]
    assert not runtime.wait_until_unreachable(URL, 0)


@pytest.mark.parametrize(
    "gone,wait,expected",
    [
        ([False], [], True),
        ([True], [True], True),
        ([True], [False, False], False),
        ([True], [False, True], True),
    ],
)
def test_terminate_checks_for_exit_before_escalation(monkeypatch, gone, wait, expected):
    fake = SimpleNamespace(name="posix", kill=Mock())
    monkeypatch.setattr(runtime, "os", fake)
    monkeypatch.setattr(runtime, "process_alive", Mock(side_effect=gone))
    monkeypatch.setattr(runtime, "_wait_gone", Mock(side_effect=wait))
    if len(wait) == 2:
        fake.kill.side_effect = [None, OSError]
    assert runtime.terminate(PID) == expected
    assert fake.kill.call_count == len(wait)


def test_windows_cleanup_with_mock_handles(tmp_path, monkeypatch):
    import subprocess

    monkeypatch.setattr(runtime, "os", SimpleNamespace(name="nt", kill=Mock()))
    api = Mock()
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(kernel32=api), raising=False)
    api.OpenProcess.side_effect = [0, 42, 43]
    api.WaitForSingleObject.side_effect = [0x102, 0]
    assert not runtime.process_alive(PID)
    assert runtime.process_alive(PID)
    assert not runtime.process_alive(PID)
    assert api.CloseHandle.call_args_list == [call(42), call(43)]
    monkeypatch.setattr(runtime, "process_alive", Mock(return_value=True))
    runtime.os.kill.side_effect = [OSError, None]
    assert not runtime.terminate(PID)
    monkeypatch.setattr(runtime, "_wait_gone", Mock(side_effect=[False, True]))
    run = Mock(side_effect=[None, subprocess.TimeoutExpired("fake", 1)])
    monkeypatch.setattr(subprocess, "run", run)
    assert runtime.terminate(PID)
    assert run.call_args.args[0][2] == str(PID)
    assert not runtime._windows_kill(PID)
    monkeypatch.setattr(lifecycle, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(lifecycle, "sys", SimpleNamespace(executable=str(tmp_path / "python.exe")))
    assert lifecycle._background_interpreter() == str(tmp_path / "python.exe")
    (tmp_path / "pythonw.exe").touch()
    assert lifecycle._background_interpreter() == str(tmp_path / "pythonw.exe")
    assert "creationflags" in lifecycle._detached()


def test_stop_only_after_verifying_service_identity(monkeypatch, instance, capsys):
    monkeypatch.setattr(lifecycle, "_candidates", lambda: [instance])
    retire = Mock()
    terminate = Mock(return_value=False)
    monkeypatch.setattr(runtime, "retire", retire)
    monkeypatch.setattr(runtime, "terminate", terminate)
    monkeypatch.setattr(runtime, "probe", Mock(return_value=None))
    monkeypatch.setattr(runtime, "request_shutdown", Mock())
    monkeypatch.setattr(runtime, "process_alive", Mock(return_value=True))
    assert lifecycle.status() == 1
    assert json.loads(capsys.readouterr().out)["process_alive"]
    assert lifecycle.stop() == 0
    terminate.assert_not_called()
    runtime.request_shutdown.assert_not_called()
    retire.assert_called_once_with(PID)
    monkeypatch.setattr(runtime, "_read_state", Mock(return_value=instance))
    monkeypatch.setattr(runtime.RuntimeState, "healthy", lambda *_: False)
    runtime.probe.return_value = {"ok": True}
    monkeypatch.setattr(runtime, "wait_until_unreachable", Mock(return_value=False))
    assert lifecycle.stop() == 1
    assert lifecycle._reuse() is None
    assert "无法关闭" in capsys.readouterr().out
    terminate.return_value = True
    runtime.wait_until_unreachable.side_effect = [False, True]
    assert lifecycle.stop() == 0
    assert retire.call_count == 2


@pytest.mark.parametrize("case", ["reuse", "ready", "timeout", "dead"])
def test_background_start_outcomes(case, instance, tmp_path, monkeypatch, capsys):
    log = tmp_path / "start.log"
    child = Mock(pid=PID, poll=Mock(return_value=1 if case == "dead" else None))
    if case == "dead":
        log.write_text("diagnostic text")
    monkeypatch.setattr(lifecycle, "_log_path", lambda _: log)
    monkeypatch.setattr(lifecycle, "_spawn", Mock(return_value=child))
    monkeypatch.setattr(lifecycle, "_reuse", lambda: instance if case == "reuse" else None)
    monkeypatch.setattr(
        runtime, "wait_until_ready", lambda *_: instance if case == "ready" else None
    )
    monkeypatch.setattr(runtime, "terminate", Mock())
    monkeypatch.setattr(lifecycle.webbrowser, "open", Mock(side_effect=OSError))
    args = SimpleNamespace(host="localhost", port=0, data_root=tmp_path)
    result = lifecycle.start(args, AppSettings(data_root=tmp_path), open_browser=True)
    assert result == int(case in {"timeout", "dead"})
    assert runtime.terminate.call_count == int(case == "timeout")
    if case != "reuse":
        assert lifecycle._spawn.call_args.args[0][-2:] == ["--data-root", str(tmp_path)]
    output = capsys.readouterr().out
    assert {
        "dead": "diagnostic text",
        "timeout": "日志目录",
        "ready": "手动访问",
        "reuse": "已在运行",
    }[case] in output


@pytest.mark.parametrize("failure", [KeyboardInterrupt, RuntimeError])
def test_foreground_failure_always_closes_resources(failure, tmp_path, monkeypatch, capsys):
    settings = AppSettings(data_root=tmp_path)
    server = Mock(server_port=1234, serve_forever=Mock(side_effect=failure))
    studio = Mock(close=Mock(side_effect=RuntimeError))
    monkeypatch.setattr(main, "Preferences", Mock())
    monkeypatch.setattr(main, "_session_settings", lambda *_: settings)
    monkeypatch.setattr(main, "configure_logging", Mock())
    monkeypatch.setattr(DesktopWorkspace, "open", Mock(return_value=Mock(settings=settings)))
    monkeypatch.setattr(state, "StudioState", Mock(return_value=studio))
    monkeypatch.setattr(main, "_bind", Mock(return_value=server))
    monkeypatch.setattr(runtime, "publish", Mock())
    monkeypatch.setattr(runtime, "retire", Mock(side_effect=OSError))
    monkeypatch.setattr(main.webbrowser, "open", Mock(side_effect=OSError))
    monkeypatch.setattr(main, "_fatal_dialog", Mock())
    assert main.main([]) == int(failure is RuntimeError)
    assert "手动访问" in capsys.readouterr().out
    server.server_close.assert_called_once()
    studio.close.assert_called_once()
    runtime.retire.assert_called_once()
    monkeypatch.setattr(lifecycle, "start", Mock(side_effect=OSError("simulated start failure")))
    assert main.main(["--start"]) == 1


def test_no_terminal_and_dialog_fallback(monkeypatch):
    box = Mock(side_effect=[None, OSError])
    monkeypatch.setattr(
        ctypes, "windll", SimpleNamespace(user32=SimpleNamespace(MessageBoxW=box)), raising=False
    )
    for stream in (None, Mock(write=Mock(side_effect=OSError))):
        fake = SimpleNamespace(platform="win32", stdout=stream)
        monkeypatch.setattr(main, "sys", fake)
        monkeypatch.setattr(lifecycle, "sys", fake)
        main._write("test")
        lifecycle._say("test")
        main._fatal_dialog("test")
    assert box.call_count == 2


@pytest.mark.parametrize("outcome", ["exit", "ready", "timeout"])
def test_child_exit_is_reaped_while_waiting_without_shortening_slow_start(
    monkeypatch, instance, outcome
):
    # A zombie still appears alive to a PID-only check on Unix.
    now = 0.0

    def advance(seconds):
        nonlocal now
        now += seconds

    child = Mock(pid=PID, poll=lambda: 1 if outcome == "exit" and now >= 0.3 else None)
    monkeypatch.setattr(runtime, "time", SimpleNamespace(monotonic=lambda: now, sleep=advance))
    monkeypatch.setattr(runtime, "process_alive", lambda _: True)
    monkeypatch.setattr(
        runtime, "read", lambda: instance if now >= 42 and outcome == "ready" else None
    )
    monkeypatch.setattr(runtime.RuntimeState, "healthy", lambda self: True)
    result = runtime.wait_until_ready(PID, lifecycle.READY_TIMEOUT, child.poll)
    if outcome == "exit":
        assert result is None and now < 1
    elif outcome == "ready":
        assert result is instance and 42 <= now < lifecycle.READY_TIMEOUT
    else:
        assert result is None and now >= lifecycle.READY_TIMEOUT


def test_detached_child_reports_to_parent_without_modal_dialog(tmp_path, monkeypatch):
    spawn = Mock()
    monkeypatch.setattr(lifecycle.subprocess, "Popen", spawn)
    lifecycle._spawn(["synthetic-child"], tmp_path / "log")
    child = spawn.call_args.kwargs["env"]
    monkeypatch.setenv(lifecycle.LAUNCHER_CHILD_ENV, child[lifecycle.LAUNCHER_CHILD_ENV])
    monkeypatch.setattr(main, "sys", SimpleNamespace(platform="win32"))
    box = Mock()
    monkeypatch.setattr(
        ctypes, "windll", SimpleNamespace(user32=SimpleNamespace(MessageBoxW=box)), raising=False
    )
    main._fatal_dialog("synthetic failure")
    box.assert_not_called()
