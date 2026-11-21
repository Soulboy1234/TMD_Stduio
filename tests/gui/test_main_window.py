import os
import subprocess
import sys
from pathlib import Path


def test_main_window_starts_and_closes(tmp_path: Path) -> None:
    data_root = tmp_path / "workspace"
    smoke_test = """
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow
from thermodensity import APP_NAME, __version__
from thermodensity.app.main import main
from thermodensity.core.config import load_settings

app = QApplication([])

def inspect_window():
    windows = [widget for widget in app.topLevelWidgets() if isinstance(widget, QMainWindow)]
    assert len(windows) == 1
    window = windows[0]
    assert window.isVisible()
    assert window.windowTitle() == APP_NAME
    settings = load_settings()
    labels = {label.text() for label in window.findChildren(QLabel)}
    assert {__version__, str(settings.data_root), str(settings.log_dir)} <= labels
    window.close()

def check_window():
    try:
        inspect_window()
    except AssertionError:
        import traceback
        traceback.print_exc()
        app.exit(1)

QTimer.singleShot(0, check_window)
raise SystemExit(main([]))
"""
    result = subprocess.run(
        [sys.executable, "-c", smoke_test],
        cwd=tmp_path,
        env={
            **os.environ,
            "QT_QPA_PLATFORM": "offscreen",
            "THERMODENSITY_DATA_ROOT": str(data_root),
        },
        capture_output=True,
        text=True,
        timeout=20,
    )

    assert result.returncode == 0, result.stderr
    assert "Desktop window opened" in (data_root / "logs" / "app.log").read_text()


def test_first_launch_persists_selected_root_and_environment_overrides(tmp_path: Path) -> None:
    smoke_test = """
from pathlib import Path
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog
from thermodensity.app.main import main
from thermodensity.gui.main_window import MainWindow
from thermodensity.gui.preferences import DesktopPreferences
import thermodensity.gui.preferences as preferences_module
from unittest.mock import patch

app = QApplication([])
expected = Path("chosen-data").resolve()
settings = QSettings(str(Path("desktop.ini").resolve()), QSettings.Format.IniFormat)
preferences = DesktopPreferences(settings)
assert preferences.data_root is None
timer = QTimer()

def check():
    windows = [widget for widget in app.topLevelWidgets() if isinstance(widget, MainWindow)]
    if not windows or windows[0].worker is not None:
        return
    timer.stop()
    window = windows[0]
    assert window.workspace is not None
    assert window.settings.data_root == expected
    assert preferences.data_root == expected
    assert window.settings.database_path.is_file()
    window.close()

timer.timeout.connect(check)
timer.start(10)
with patch.object(preferences_module, "DesktopPreferences", return_value=preferences), patch.object(
    QFileDialog, "getExistingDirectory", return_value=str(expected)
) as directory:
    assert main([]) == 0
    directory.assert_called_once()

import os
os.environ["THERMODENSITY_DATA_ROOT"] = str(Path("pinned-data").resolve())
assert preferences.root_pinned
assert preferences.data_root == expected
"""
    result = subprocess.run(
        [sys.executable, "-c", smoke_test],
        cwd=tmp_path,
        env={
            **{key: value for key, value in os.environ.items() if key != "THERMODENSITY_DATA_ROOT"},
            "QT_QPA_PLATFORM": "offscreen",
        },
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
