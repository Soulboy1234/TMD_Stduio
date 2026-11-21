"""Console and desktop entry point."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from thermodensity import APP_NAME, __version__
from thermodensity.core.config import AppSettings, load_settings
from thermodensity.core.exceptions import ThermoDensityError


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="thermodensity", description=APP_NAME)
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.parse_args(argv)

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QFileDialog

    from thermodensity.gui.main_window import MainWindow
    from thermodensity.gui.preferences import DesktopPreferences

    app = QApplication.instance() or QApplication([APP_NAME])
    app.setApplicationName(APP_NAME)
    preferences = DesktopPreferences()
    try:
        settings = load_settings()
        if not preferences.root_pinned:
            root = preferences.data_root
            if root is None:
                folder = QFileDialog.getExistingDirectory(
                    None, "首次启动 · 选择数据根目录", str(settings.data_root.parent)
                )
                if not folder:
                    return 0
                root = Path(folder)
            settings = AppSettings.model_validate({**settings.model_dump(), "data_root": root})
    except ThermoDensityError as error:
        print(f"{APP_NAME}: {error}", file=sys.stderr)
        return 1

    window = MainWindow(settings, preferences)
    window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    window.show()
    return app.exec()
