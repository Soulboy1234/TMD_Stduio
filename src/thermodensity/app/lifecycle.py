"""Start the console in the background, stop it, or report its state.

``thermodensity --start`` is what the double-click scripts call: it reuses a
console that is already listening, otherwise it launches a detached child that
serves the page, waits for the runtime record to appear and opens the browser.
``--stop`` shuts down every console registered for this user and falls back to
signalling the process, so the same command also closes a console started in a
terminal.

Both commands read the instance list, not only the latest record: a record is
overwritten by the next start and can be lost, while the consoles it used to
describe keep serving. Anything left behind is still addressable, so ``--stop``
always closes it and ``--start`` adopts it instead of stacking a second copy.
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

LAUNCHER_CHILD_ENV = "THERMODENSITY_LAUNCHER_CHILD"
READY_TIMEOUT = 45.0
STOP_TIMEOUT = 20.0
# A console busy with a grid run can take a moment to answer, so the reuse
# probe is more patient than the plain health check.
REUSE_TIMEOUT = 5.0


def start(
    args: argparse.Namespace,
    settings: AppSettings,
    *,
    open_browser: bool,
) -> int:
    """Reuse or launch a background console. Returns a process exit code."""
    runtime.console_host(args.host)
    existing = _reuse()
    if existing is not None:
        _say(f"{APP_NAME} 已在运行：{existing.url}")
        _say(f"数据根 {existing.data_root}")
        if open_browser:
            _open(existing.url)
        return 0

    log_path = _log_path(settings)
    command = _child_command(args)
    child = _spawn(command, log_path)
    state = runtime.wait_until_ready(child.pid, READY_TIMEOUT, child.poll)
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
    states = _candidates()
    if not states:
        _say(f"{APP_NAME} 未在运行。")
        return 0
    if len(states) == 1:
        _say(f"正在停止 {APP_NAME}（{states[0].url}）…")
    else:
        _say(f"发现 {len(states)} 个控制台实例，正在逐个停止…")

    failed = [state for state in states if not _close(state, timeout)]
    if not failed:
        _say("已停止。")
        return 0
    for state in failed:
        _say(f"无法停止 {state.url}（pid {state.pid}），请手动结束该进程。")
    return 1


def status() -> int:
    states = _candidates()
    primary = next((state for state in states if state.healthy()), None)
    if primary is None and states:
        primary = states[0]
    payload: dict[str, Any]
    if primary is None:
        payload = {"running": False}
    else:
        payload = {
            "running": primary.healthy(),
            "pid": primary.pid,
            "url": primary.url,
            "port": primary.port,
            "data_root": primary.data_root,
            "started_at": primary.started_at,
            "process_alive": runtime.process_alive(primary.pid),
        }
    payload["instances"] = len(states)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("running") else 1


def _reuse() -> runtime.RuntimeState | None:
    """Reuse this installation's healthy console and close every other leftover."""
    kept: runtime.RuntimeState | None = None
    for state in _candidates():
        if (
            kept is None
            and state.belongs_to_current_installation()
            and state.healthy(REUSE_TIMEOUT)
        ):
            kept = state
            # Repair a record that was overwritten by another instance or lost.
            runtime.publish(state)
            continue
        _say(f"关闭已有实例：{state.url}（pid {state.pid}）")
        if not _close(state, STOP_TIMEOUT):
            _say(f"无法关闭 {state.url}（pid {state.pid}），请手动结束该进程。")
    return kept


def _candidates() -> list[runtime.RuntimeState]:
    """Every console this user still runs: the latest record plus the instance list."""
    states: list[runtime.RuntimeState] = []
    record = runtime.read()
    if record is not None:
        if runtime.process_alive(record.pid):
            states.append(record)
        else:
            runtime.retire(record.pid)
    for state in runtime.instances():
        if all(state.pid != item.pid for item in states):
            states.append(state)
    return states


def _close(state: runtime.RuntimeState, timeout: float) -> bool:
    """Ask one console to exit, falling back to the process. True when it is gone."""
    if runtime.probe(state.url, runtime.PROBE_TIMEOUT) is None:
        # Not serving any more; the pid may already belong to another program,
        # so never signal a process we could not verify.
        runtime.retire(state.pid)
        return True
    runtime.request_shutdown(state.url)
    if not runtime.wait_until_unreachable(state.url, timeout):
        _say(f"控制台未响应退出请求，改按进程终止（pid {state.pid}）。")
        if not runtime.terminate(state.pid) or not runtime.wait_until_unreachable(state.url, 5.0):
            return False
    runtime.retire(state.pid)
    return True


def _child_command(args: argparse.Namespace) -> list[str]:
    command = [
        _background_interpreter(),
        "-m",
        "thermodensity",
        "--no-browser",
        "--host",
        runtime.console_host(args.host),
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
    # The parent surfaces startup errors from this log. A modal child dialog on
    # Windows would prevent it from observing an early exit until the timeout.
    environment[LAUNCHER_CHILD_ENV] = "1"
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
