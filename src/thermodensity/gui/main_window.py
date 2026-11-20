"""Minimal PySide6 window for the initialized desktop application."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout, QLabel, QMainWindow, QWidget

from thermodensity import APP_NAME, __version__
from thermodensity.core.config import AppSettings


class MainWindow(QMainWindow):
    def __init__(self, settings: AppSettings) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(640, 230)

        panel = QWidget(self)
        details = QFormLayout(panel)
        details.setContentsMargins(24, 24, 24, 24)
        details.setVerticalSpacing(12)
        for title, value in (
            ("版本", __version__),
            ("数据目录", str(settings.data_root)),
            ("日志目录", str(settings.log_dir)),
        ):
            label = QLabel(value, panel)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setWordWrap(True)
            details.addRow(title, label)
        self.setCentralWidget(panel)
        self.statusBar().showMessage("桌面程序就绪")
