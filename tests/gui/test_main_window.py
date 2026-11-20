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
