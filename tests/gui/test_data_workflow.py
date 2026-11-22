import time
from threading import Event

import httpx
from PySide6.QtCore import QDateTime, QEvent, QSettings, Qt, QTimer
from PySide6.QtWidgets import QApplication
from test_grid_workflow import pump_until

from thermodensity.core.config import AppSettings
from thermodensity.gui.main_window import MainWindow
from thermodensity.gui.preferences import DesktopPreferences


def test_sync_failure_retry_and_cancel_keep_desktop_responsive(tmp_path, monkeypatch):
    app = QApplication.instance()
    client = httpx.Client
    calls = []
    started = Event()
    fail = True

    def request(req):
        calls.append(req)
        started.set()
        time.sleep(0.09)
        if fail:
            raise httpx.ConnectError("fixture offline")
        return httpx.Response(
            200, json={"datetime": ["2025-01-01T00:00:00Z"], "Kp": [3.0], "status": ["def"]}
        )

    monkeypatch.setattr(
        "thermodensity.services.desktop_data.httpx.Client",
        lambda **kwargs: client(transport=httpx.MockTransport(request), **kwargs),
    )
    preferences = DesktopPreferences(
        QSettings(str(tmp_path / "gui.ini"), QSettings.Format.IniFormat)
    )
    window = MainWindow(
        AppSettings(data_root=tmp_path, sync_max_attempts=1, sync_min_request_interval_seconds=0),
        preferences,
    )
    window.show()
    try:
        pump_until(app, lambda: window.worker is None)
        window.show_page(window.sync_page)
        pump_until(app, lambda: window.worker is None)
        page = window.sync_page
        page.select_product("gfz", "Kp")
        page.period.start.setDateTime(QDateTime.fromString("2025-01-01T00:00:00Z", Qt.ISODate))
        page.period.end.setDateTime(QDateTime.fromString("2025-01-01T03:00:00Z", Qt.ISODate))

        ticks = []
        timer = QTimer()
        timer.timeout.connect(lambda: ticks.append(1) if started.is_set() else None)
        timer.start(15)
        page.backfill.click()
        pump_until(app, lambda: window.worker is None)
        timer.stop()
        assert ticks and len(calls) == 1
        assert "fixture offline" in page.result.toPlainText()
        assert "missing" in page.result.toPlainText()
        assert page.jobs.rowCount() >= 1

        fail = False
        page.jobs.selectRow(0)
        page.retry.click()
        pump_until(app, lambda: window.worker is None)
        assert len(calls) == 2
        assert "available" in page.result.toPlainText()

        page.source_enabled.setChecked(False)
        page.backfill.click()
        pump_until(app, lambda: window.worker is None)
        assert "已停用" in window.status.text()
        assert len(calls) == 2
        page.source_enabled.setChecked(True)

        started.clear()
        page.update_button.click()
        pump_until(app, started.is_set)
        window.cancel_button.click()
        assert "正在取消" in window.status.text()
        pump_until(app, lambda: window.worker is None)
        assert "已取消" in window.status.text()
        assert len(calls) == 3
        assert window.workspace.data.jobs().iloc[0].error_message == "操作已取消"
        page.job_status.setCurrentIndex(page.job_status.findData("cancelled"))
        assert page.jobs_data.status.tolist() == ["cancelled"]
        page.jobs.selectRow(0)
        product, original_window = page.retryable_job()
        assert product.product_id == "Kp" and original_window.start.hour == 0

        window.show_page(window.browse_page)
        browser = window.browse_page
        browser.period.start.setDateTime(page.period.start.dateTime())
        browser.period.end.setDateTime(page.period.end.dateTime())
        browser.query.click()
        pump_until(app, lambda: window.worker is None)
        assert browser.table.rowCount() == 1
        exported = tmp_path / "observations.csv"
        window.export_observations(exported)
        pump_until(app, lambda: window.worker is None)
        assert "gfz" in exported.read_text()
    finally:
        window.close()
        pump_until(app, lambda: window.worker is None)
        window.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
