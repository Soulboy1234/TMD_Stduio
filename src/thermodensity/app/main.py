"""Launch the local console, open the default browser, and keep serving until exit."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from thermodensity import APP_NAME, __version__
from thermodensity.app import lifecycle
from thermodensity.core.config import AppSettings, load_settings
from thermodensity.core.exceptions import ThermoDensityError
from thermodensity.core.logging import configure_logging
from thermodensity.web import runtime
from thermodensity.web.preferences import Preferences

if TYPE_CHECKING:
    from thermodensity.web.state import StudioState

logger = logging.getLogger(__name__)
DEFAULT_PORT = 8765


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="thermodensity", description=APP_NAME)
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument("--host", default=runtime.CONSOLE_HOST, help="127.0.0.1 or localhost")
    parser.add_argument(
        "--port", type=int, default=DEFAULT_PORT, help="0 selects a free port (default: 8765)"
    )
    parser.add_argument("--no-browser", action="store_true", help="Do not open a browser")
    parser.add_argument("--data-root", type=Path, help="Explicit data root for this session")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--start",
        action="store_true",
        help="Serve in the background, then return (reuses a running console)",
    )
    mode.add_argument("--stop", action="store_true", help="Stop the recorded console")
    mode.add_argument("--status", action="store_true", help="Print the console state as JSON")
    args = parser.parse_args(argv)

    if args.stop:
        return lifecycle.stop()
    if args.status:
        return lifecycle.status()

    try:
        args.host = runtime.console_host(args.host)
    except ValueError as error:
        parser.error(str(error))

    preferences = Preferences()
    state: StudioState | None = None
    server: Any = None
    try:
        settings = _session_settings(args, preferences)
    except (ThermoDensityError, OSError) as error:
        # Settings failures happen before logging is configured; keep stderr readable.
        _fail(error)
        return 1
    if args.start:
        try:
            return lifecycle.start(args, settings, open_browser=not args.no_browser)
        except (OSError, ValueError, RuntimeError) as error:
            _fail(error)
            return 1
    # Only the serving process needs the scientific stack. The launcher may
    # simply reopen an existing console without ever creating a workspace.
    from thermodensity.services.desktop_workspace import DesktopWorkspace
    from thermodensity.web.state import ApiError, StudioState

    try:
        configure_logging(settings.log_dir, settings.log_level)
        workspace = DesktopWorkspace.open(settings)
        if not preferences.root_pinned and args.data_root is None:
            # A one-off --data-root must not overwrite the remembered default.
            preferences.set_data_root(workspace.settings.data_root)
        state = StudioState(workspace.settings, preferences, workspace)
        server = _bind(state, args.host, args.port)
        url = f"http://{args.host}:{server.server_port}/"
        runtime.publish(
            runtime.RuntimeState.create(
                os.getpid(), url, server.server_port, workspace.settings.data_root
            )
        )
        _write(f"{APP_NAME} {__version__}\n")
        _write(f"本地控制台: {url}\n")
        _write("关闭此进程、点击页面右上角“退出”，或执行 thermodensity --stop 即可停止服务。\n")
        logger.info("Console opened (%s) at %s", __version__, url)
        if not args.no_browser:
            try:
                webbrowser.open(url)
            except OSError as error:
                logger.warning("Could not open the default browser: %s", error)
                _write(f"无法自动打开浏览器，请手动访问 {url}\n")
        server.serve_forever(poll_interval=0.2)
        return 0
    except KeyboardInterrupt:
        _write("已停止本地控制台。\n")
        return 0
    except (ThermoDensityError, ApiError, OSError, ValueError, RuntimeError) as error:
        logger.exception("Console startup failed")
        _fail(error)
        return 1
    finally:
        if server is not None:
            server.server_close()
        if state is not None:
            try:
                state.close()
            except Exception:
                logger.exception("Failed to close the console workspace")
        _clear_runtime()


def _clear_runtime() -> None:
    """Drop this process' instance entry, and the record only when it owns it."""
    try:
        runtime.retire(os.getpid())
    except OSError:
        logger.exception("Could not clear the runtime record")


def _fail(error: BaseException) -> None:
    message = f"{APP_NAME} 无法启动：{error}"
    print(message, file=sys.stderr)
    _fatal_dialog(message)


def _session_settings(args: argparse.Namespace, preferences: Preferences) -> AppSettings:
    settings = load_settings()
    root = args.data_root
    if root is None and not preferences.root_pinned:
        root = preferences.data_root
    if root is not None:
        settings = AppSettings.model_validate({**settings.model_dump(), "data_root": root})
    return settings


def _bind(state: StudioState, host: str, port: int) -> Any:
    from thermodensity.web.server import create_server

    try:
        return create_server(state, host, port)
    except OSError:
        if port != DEFAULT_PORT:
            raise
        logger.warning("Port %s is busy; selecting a free loopback port", port)
        return create_server(state, host, 0)


def _write(text: str) -> None:
    stream = sys.stdout
    if stream is None:
        return
    try:
        stream.write(text)
        stream.flush()
    except (OSError, ValueError):
        pass


def _fatal_dialog(message: str) -> None:
    """A shortcut starts pythonw without a console, so surface fatal errors visibly."""
    if sys.platform != "win32" or os.environ.get(lifecycle.LAUNCHER_CHILD_ENV) == "1":
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x10)
    except Exception:
        logger.exception("Could not show the Windows error dialog")
