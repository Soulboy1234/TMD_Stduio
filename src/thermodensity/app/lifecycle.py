"""Start the console in the background, stop it, or report its state.

``thermodensity --start`` is what the double-click scripts call: it reuses a
console that is already listening, otherwise it launches a detached child that
serves the page, waits for the runtime record to appear and opens the browser.
``--stop`` asks the recorded instance to shut down and falls back to signalling
the process, so the same command also closes a console started in a terminal.
"""

import argparse
import json
import os
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Any

from thermodensity import APP_NAME
from thermodensity.core.config import AppSettings
from thermodensity.web import runtime

READY_TIMEOUT = 45.0
STOP_TIMEOUT = 20.0


def start(
    args: argparse.Namespace,
    settings: AppSettings,
    *,
    open_browser: bool,
) -> int:
    """Reuse or launch a background console. Returns a process exit code."""
    existing = runtime.read()
    if existing is not None and existing.healthy():
        _say(f"{APP_NAME} 已在运行：{existing.url}")
        _say(f"数据根 {existing.data_root}")
        if open_browser:
            _open(existing.url)
        return 0
    if existing is not None:
        # A stale record from a crash: the process is gone or wedged.
        runtime.clear()

    log_path = _log_path(settings)
    command = _child_command(args)
    child = _spawn(command, log_path)
    state = runtime.wait_until_ready(child.pid, READY_TIMEOUT)
    if state is None:
        if child.poll() is None:
            runtime.terminate(child.pid)
        detail = _tail(log_path)
        _say(f"{APP_NAME} 未能启动。")
        if detail:
            _say("启动日志（末尾）：")
            _say(detail)
        else:
            _say(f"请查看日志目录：{log_path}")
        return 1

    _say(f"{APP_NAME} 已启动：{state.url}")
    _say(f"进程 {state.pid} · 数据根 {state.data_root}")
    _say(f"日志 {log_path}")
    _say("关闭：双击停止脚本，或执行 thermodensity --stop")
    if open_browser:
        _open(state.url)
    return 0


def stop(timeout: float = STOP_TIMEOUT) -> int:
    state = runtime.read()
    if state is None:
        _say(f"{APP_NAME} 未在运行。")
        return 0
    if not state.healthy() and not runtime.process_alive(state.pid):
        runtime.clear()
        _say(f"{APP_NAME} 未在运行（已清理过期记录）。")
        return 0

    _say(f"正在停止 {APP_NAME}（{state.url}）…")
    runtime.request_shutdown(state.url)
    if runtime.wait_until_stopped(state.pid, timeout):
        runtime.clear()
        _say("已停止。")
        return 0

    _say("控制台未响应退出请求，改按进程终止。")
    if runtime.terminate(state.pid):
        runtime.clear()
        _say("已停止。")
        return 0
    _say(f"无法停止进程 {state.pid}，请手动结束该进程。")
    return 1


def status() -> int:
    state = runtime.read()
    payload: dict[str, Any]
    if state is None:
        payload = {"running": False}
    else:
        payload = {
            "running": state.healthy(),
            "pid": state.pid,
            "url": state.url,
            "port": state.port,
            "data_root": state.data_root,
            "started_at": state.started_at,
            "process_alive": runtime.process_alive(state.pid),
        }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("running") else 1


def _child_command(args: argparse.Namespace) -> list[str]:
    command = [
        _background_interpreter(),
        "-m",
        "thermodensity",
        "--no-browser",
        "--host",
        str(args.host),
        "--port",
        str(args.port),
    ]
    if args.data_root is not None:
        # Only forward a root the user asked for, so the child keeps honouring
        # the remembered default otherwise.
        command += ["--data-root", str(args.data_root)]
    return command


def _background_interpreter() -> str:
    executable = Path(sys.executable)
    if os.name == "nt":
        windowless = executable.with_name("pythonw.exe")
        if windowless.is_file():
            return str(windowless)
    return str(executable)


def _spawn(command: list[str], log_path: Path) -> "subprocess.Popen[bytes]":
    log_path.parent.mkdir(parents=True, exist_ok=True)
    environment = dict(os.environ)
    environment.setdefault("PYTHONIOENCODING", "utf-8")
    with log_path.open("ab") as log:
        log.write(f"\n--- {APP_NAME} start ---\n".encode())
        log.flush()
        return subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            cwd=Path.cwd(),
            env=environment,
            close_fds=True,
            **_detached(),
        )


def _detached() -> dict[str, Any]:
    if os.name == "nt":
        flags = int(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)) | int(
            getattr(subprocess, "DETACHED_PROCESS", 0)
        )
        return {"creationflags": flags}
    return {"start_new_session": True}


def _log_path(settings: AppSettings) -> Path:
    return settings.log_dir / "console.out"


def _tail(path: Path, lines: int = 12) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(text.strip().splitlines()[-lines:])


def _open(url: str) -> None:
    try:
        webbrowser.open(url)
    except OSError:
        _say(f"无法自动打开浏览器，请手动访问 {url}")


def _say(text: str) -> None:
    stream = sys.stdout
    if stream is None:
        return
    try:
        stream.write(text + "\n")
        stream.flush()
    except (OSError, ValueError):
        pass
