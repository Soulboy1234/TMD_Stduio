"""Console and desktop entry point."""

import argparse
import logging
import sys
from collections.abc import Sequence

from thermodensity import APP_NAME, __version__
from thermodensity.app.bootstrap import initialize_application
from thermodensity.core.exceptions import ThermoDensityError

logger = logging.getLogger(__name__)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="thermodensity", description=APP_NAME)
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.parse_args(argv)

    try:
        settings = initialize_application()
    except ThermoDensityError as error:
        print(f"{APP_NAME}: {error}", file=sys.stderr)
        return 1

    from PySide6.QtWidgets import QApplication

    from thermodensity.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([APP_NAME])
    app.setApplicationName(APP_NAME)
    window = MainWindow(settings)
    window.show()
    logger.info("Desktop window opened (%s)", __version__)
    return app.exec()
