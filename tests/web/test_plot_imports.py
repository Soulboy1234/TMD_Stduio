"""The console can serve its first empty workspace without building a font cache."""

import os
import subprocess
import sys
from pathlib import Path


def test_empty_console_defers_plotting_imports(tmp_path: Path) -> None:
    # Use a fresh interpreter: other tests import Matplotlib during collection.
    script = """
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from thermodensity.core.config import AppSettings
from thermodensity.services.desktop_workspace import DesktopWorkspace
from thermodensity.web.preferences import Preferences
from thermodensity.web.server import create_server
from thermodensity.web.state import StudioState

workspace = DesktopWorkspace.open(AppSettings())
try:
    state = StudioState(workspace.settings, Preferences(), workspace)
    with create_server(state):
        assert state.bootstrap()["version"]
        assert state.results("simulation")["kind"] is None
        assert not state.library_payload("grid")["results"]
        assert "matplotlib.font_manager" not in sys.modules
        assert "cartopy" not in sys.modules

        # The first map request loads Cartopy on a short-lived HTTP worker.
        # Subsequent simulations must still be able to start a Git subprocess.
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(__import__, "cartopy").result()
        subprocess.run([sys.executable, "-c", "pass"], check=True)
finally:
    workspace.close()
"""
    subprocess.run(
        [sys.executable, "-c", script],
        check=True,
        cwd=tmp_path,
        env={
            **os.environ,
            "THERMODENSITY_DATA_ROOT": str(tmp_path / "data"),
            "THERMODENSITY_PREFERENCES": str(tmp_path / "preferences.json"),
            "MPLCONFIGDIR": str(tmp_path / "mpl"),
        },
        timeout=60,
    )
