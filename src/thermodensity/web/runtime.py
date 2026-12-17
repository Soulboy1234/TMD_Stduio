"""Runtime record of the running console, shared by the launcher and stop scripts.

Every console publishes two things next to the preferences file once it is
listening: ``runtime.json``, the record of the most recently started instance,
and ``instances/<pid>.json``, one entry per live console. The instance list is
what makes stopping reliable: a single record is overwritten by the next start
or lost when a process is killed, and an instance whose record is gone would
otherwise keep serving with no way to address it.

The start/stop commands read the record to reuse a live console, and read the
instance list to find every console that still runs, so a double-click script
only has to call ``thermodensity --start`` or ``--stop``.  Each record also
contains an opaque identity for the package copy that created it, so it does
not expose a machine path or silently reuse a console from another checkout.
"""

import json
import os
import signal
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from threading import RLock
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from thermodensity.core.files import atomic_output, portable_path

CONSOLE_HOST = "127.0.0.1"
RUNTIME_ENV = "THERMODENSITY_RUNTIME"
PROBE_TIMEOUT = 2.0
INSTANCE_DIR = "instances"
_lock = RLock()


def console_host(host: str) -> str:
    """Use one numeric bind address even for the conventional local alias."""
    if not isinstance(host, str) or host.lower() not in (CONSOLE_HOST, "localhost"):
        raise ValueError(f"--host must be {CONSOLE_HOST} or localhost")
    return CONSOLE_HOST


def installation_id() -> str:
    """Return an opaque identity for this package copy without storing its path."""
    package = Path(__file__).resolve().parents[1]
    return sha256(os.fsencode(package)).hexdigest()


def default_runtime_path() -> Path:
    """Return the per-user runtime record, honouring an explicit override."""
    override = os.environ.get(RUNTIME_ENV)
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "ThermoDensity Studio" / "runtime.json"
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "thermodensity-studio" / "runtime.json"


@dataclass(frozen=True)
class RuntimeState:
    pid: int
    url: str
    port: int
    data_root: str
    started_at: str
    installation_id: str | None = None

    @classmethod
    def create(cls, pid: int, url: str, port: int, data_root: Path) -> "RuntimeState":
        return cls(
            pid,
            url,
            port,
            portable_path(data_root),
            datetime.now(UTC).isoformat(),
            installation_id(),
        )

    def belongs_to_current_installation(self) -> bool:
        """True when this console was launched from the current package copy."""
        return self.installation_id == installation_id()

    def healthy(self, timeout: float = PROBE_TIMEOUT) -> bool:
        return probe(self.url, timeout) is not None


def instances_dir(path: Path | None = None) -> Path:
    """Directory holding one record per live console, next to the current record."""
    return (path or default_runtime_path()).parent / INSTANCE_DIR


def read(path: Path | None = None) -> RuntimeState | None:
    return _read_state(path or default_runtime_path())


def write(state: RuntimeState, path: Path | None = None) -> None:
    target = path or default_runtime_path()
    with _lock:
        _write_state(target, state)


def clear(path: Path | None = None) -> None:
    target = path or default_runtime_path()
    with _lock:
        _unlink(target)


def publish(state: RuntimeState, path: Path | None = None) -> None:
    """Register ``state`` as the current console and add it to the instance list."""
    target = path or default_runtime_path()
    with _lock:
        _write_state(target, state)
        _write_state(_instance_file(state.pid, path), state)


def retire(pid: int, path: Path | None = None) -> None:
    """Forget ``pid``: drop its instance entry and the record when it owns it."""
    with _lock:
        _unlink(_instance_file(pid, path))
        record = read(path)
        if record is None or record.pid == pid:
            clear(path)


def instances(path: Path | None = None) -> list[RuntimeState]:
    """Return the live consoles, pruning entries whose process is gone."""
    directory = instances_dir(path)
    try:
        entries = sorted(directory.glob("*.json"))
    except OSError:
        return []
    found: list[RuntimeState] = []
    for entry in entries:
        state = _read_state(entry)
        if state is None or not process_alive(state.pid):
            _unlink(entry)
            continue
        found.append(state)
    return found


def _instance_file(pid: int, path: Path | None = None) -> Path:
    return instances_dir(path) / f"{pid}.json"


def _read_state(target: Path) -> RuntimeState | None:
    with _lock:
        try:
            payload = json.loads(target.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return None
    if not isinstance(payload, dict):
        return None
    state_installation = payload.get("installation_id")
    if not isinstance(state_installation, str):
        state_installation = None
    try:
        return RuntimeState(
            pid=int(payload["pid"]),
            url=str(payload["url"]),
            port=int(payload["port"]),
            data_root=str(payload["data_root"]),
            started_at=str(payload.get("started_at", "")),
            installation_id=state_installation,
        )
    except (KeyError, TypeError, ValueError):
        return None


def _write_state(target: Path, state: RuntimeState) -> None:
    # A partially written record would read as "no console at all", so replace
    # the file atomically instead of truncating it in place.
    payload = json.dumps(asdict(state), ensure_ascii=False, indent=2) + "\n"
    with atomic_output(target, prefix="runtime-") as temporary:
        temporary.write_text(payload, encoding="utf-8")


def _unlink(target: Path) -> None:
    try:
        target.unlink()
    except FileNotFoundError:
        return
    except OSError:
        return


def probe(url: str, timeout: float = PROBE_TIMEOUT) -> dict[str, Any] | None:
    """Return the bootstrap payload when a console answers at ``url``."""
    try:
        with urlopen(url.rstrip("/") + "/api/bootstrap", timeout=timeout) as response:
            payload = json.loads(response.read() or b"null")
    except (OSError, URLError, HTTPError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def request_shutdown(url: str, timeout: float = PROBE_TIMEOUT) -> bool:
    request = Request(
        url.rstrip("/") + "/api/shutdown",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return int(response.status) == 200
    except (OSError, URLError, HTTPError, ValueError):
        return False


def process_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        return _windows_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def terminate(pid: int, grace: float = 5.0) -> bool:
    """Ask ``pid`` to exit, then force it. Returns True when it is gone."""
    if not process_alive(pid):
        return True
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return not process_alive(pid)
    if _wait_gone(pid, grace):
        return True
    if os.name == "nt":
        return _windows_kill(pid)
    try:
        os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
    except OSError:
        pass
    return _wait_gone(pid, 2.0)


def wait_until_ready(
    pid: int | None, timeout: float = 30.0, poll: Callable[[], int | None] | None = None
) -> RuntimeState | None:
    """Poll the runtime record written by the child console process."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        # A PID probe alone still sees an exited, unreaped child as alive.
        if poll is not None and poll() is not None:
            return None
        state = read()
        if state is not None and (pid is None or state.pid == pid) and state.healthy():
            return state
        if poll is None and pid is not None and not process_alive(pid):
            # The child died before publishing a usable record.
            return None
        time.sleep(0.1)
    return None


def wait_until_unreachable(url: str, timeout: float = 20.0) -> bool:
    """Wait for the console at ``url`` to stop answering; True means it is closed.

    Reachability is the signal that matters, not the pid: an exited process stays
    visible to ``os.kill(pid, 0)`` as a zombie until its parent reaps it, so a
    closed console can still look alive.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if probe(url, 1.0) is None:
            return True
        time.sleep(0.2)
    return probe(url, 1.0) is None


def _wait_gone(pid: int, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not process_alive(pid):
            return True
        time.sleep(0.05)
    return not process_alive(pid)


def _windows_alive(pid: int) -> bool:
    import ctypes

    # windll only exists on Windows, so the lookup stays indirect on purpose.
    kernel32: Any = getattr(ctypes, "windll").kernel32  # noqa: B009
    synchronize = 0x00100000
    handle = kernel32.OpenProcess(synchronize, False, pid)
    if not handle:
        return False
    try:
        # WAIT_TIMEOUT (0x102) means the process object is still signalled.
        return bool(kernel32.WaitForSingleObject(handle, 0) == 0x102)
    finally:
        kernel32.CloseHandle(handle)


def _windows_kill(pid: int) -> bool:
    import subprocess

    try:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            check=False,
            capture_output=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return not process_alive(pid)
    return _wait_gone(pid, 5.0)
