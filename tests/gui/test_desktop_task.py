from threading import Event

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from thermodensity.workers.qt_worker import DesktopWorker


def test_worker_does_not_block_qt_and_confirms_cancel(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    entered = Event()
    loop = QEventLoop()
    observations = []

    def slow(report, cancelled):
        report("running")
        entered.set()
        return cancelled.wait(3)

    worker = DesktopWorker(slow)
    worker.progress.connect(observations.append)
    worker.finished.connect(loop.quit)
    timer = QTimer()

    def tick():
        if entered.is_set():
            observations.append("timer")
            worker.request_cancel()
            timer.stop()

    timer.timeout.connect(tick)
    timer.start(10)
    worker.start()
    loop.exec()
    assert worker.error is None
    assert worker.value is True
    assert observations == ["running", "timer"]
    app.processEvents()
