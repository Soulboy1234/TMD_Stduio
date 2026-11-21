"""Dispatch blocking service calls and deliver their outcome on the Qt thread."""

import logging
from collections.abc import Callable
from threading import Event
from typing import Any

from PySide6.QtCore import QObject, QThread, Signal

logger = logging.getLogger(__name__)
Operation = Callable[[Callable[[object], None], Event], Any]


class DesktopWorker(QThread):
    progress = Signal(object)

    def __init__(self, operation: Operation, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.operation = operation
        self.cancelled = Event()
        self.value: Any = None
        self.error: Exception | None = None

    def request_cancel(self) -> None:
        self.cancelled.set()

    def run(self) -> None:
        try:
            self.value = self.operation(self.progress.emit, self.cancelled)
        except Exception as error:
            logger.exception("Desktop operation failed")
            self.error = error
