"""Drive visible Qt windows against copied Phase 3 archives and record native evidence."""

import argparse
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

import cartopy.crs as ccrs
import httpx
import numpy as np
import pandas as pd
import xarray as xr
from cartopy.mpl.feature_artist import FeatureArtist
from cartopy.mpl.geoaxes import GeoAxes
from PIL import Image
from PySide6.QtCore import QDateTime, QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from thermodensity.core.config import AppSettings
from thermodensity.core.files import file_sha256
from thermodensity.core.result import result_hash
from thermodensity.gui.main_window import MainWindow
from thermodensity.gui.preferences import DesktopPreferences
from thermodensity.gui.widgets.maps import GridResults

STAMP = "2025-01-01T12:00:00Z"
MODELS = ("nrlmsis21", "jb2008")
HASHES = (
    "a155e9510a74b0693bade869ba891e5d07d6a065e9acb802e8f74207060048e5",
    "86ceb05f500553fa0a769ea14109d469178602603af8e140756d22d71a45c7a6",
)
LEFT = Qt.MouseButton.LeftButton


def wait_for(condition: Callable[[], bool], *, timeout: float = 60) -> None:
    start = time.monotonic()
    while not condition():
        QApplication.processEvents()
        time.sleep(0.004)
        if time.monotonic() - start > timeout:
            raise TimeoutError("Desktop operation did not finish")
    QApplication.processEvents()


def idle(window: MainWindow) -> None:
    wait_for(lambda: window.worker is None)
    if window.status.text().startswith("失败"):
        raise RuntimeError(window.log.toPlainText())


def click(button: QPushButton) -> None:
    assert button.isVisible() and button.isEnabled(), button.text()
    QTest.mouseClick(button, LEFT)


def screenshot(window: MainWindow, directory: Path, name: str) -> str:
    assert window.isVisible()
    QTest.qWait(90)
    path = directory / (name + ".png")
    assert window.grab().save(str(path))
    return path.name


def verify_results(window: MainWindow, *, expected_status: str) -> GridResults:
    results = window.results
    assert results is not None and len(results.fields) == 2
    for field, record, model, digest in zip(
        results.fields, results.records, MODELS, HASHES, strict=True
    ):
        assert field.model_id == model
        assert field.request.shape == (91, 180)
        assert result_hash(field) == record["result_hash"] == digest
        assert record["status"] == expected_status
        assert record["request"]["altitude_km"] == 400
        assert record["request"]["time_utc"] == "2025-01-01T12:00:00+00:00"
    assert results.records[0]["driver_mode"] == "database"
    assert results.records[0]["request"]["synchronize"] is False
    assert results.records[1]["driver_mode"] == "automatic"
    return results


def select_task(window: MainWindow, task: str) -> None:
    window.history.task.setText(task)
    window.show_page(window.history)
    idle(window)
    assert window.history.table.rowCount() == 2
    window.history.table.selectAll()


def history_button(window: MainWindow, title: str) -> QPushButton:
    return next(
        button for button in window.history.findChildren(QPushButton) if button.text() == title
    )


def check_bundle(window: MainWindow, root: Path, results: GridResults) -> dict[str, Any]:
    workspace = window.workspace
    assert workspace is not None
    root.mkdir(exist_ok=True)
    before = set(root.glob("grid-*"))
    # Fix only the destination dialog response. The native export button invokes the actual worker.
    with patch(
        "thermodensity.gui.main_window.QFileDialog.getExistingDirectory", return_value=str(root)
    ):
        click(window.export_button)
        idle(window)
    (bundle,) = set(root.glob("grid-*")) - before
    files = sorted(bundle.iterdir())
    assert len(files) == 14
    for field in results.fields:
        density = np.asarray(field.density_kg_m3)
        with xr.open_dataset(bundle / f"{field.model_id}.nc", engine="h5netcdf") as dataset:
            assert dataset.density.shape == (1, 1, 91, 180)
            assert dataset.density.dims == ("time", "altitude", "latitude", "longitude")
            assert dataset.density.attrs["units"] == "kg m-3"
            assert json.loads(dataset.attrs["run_metadata"])["run_id"] == field.run_id
            assert json.loads(dataset.source_metadata.item())[0]["driver_time_tags"]
            np.testing.assert_array_equal(dataset.latitude, field.latitude_deg[:, 0])
            np.testing.assert_array_equal(dataset.longitude, field.longitude_deg[0, :])
            np.testing.assert_array_equal(dataset.density[0, 0], density)
        csv = pd.read_csv(bundle / f"{field.model_id}.csv", float_precision="round_trip")
        parquet = pd.read_parquet(bundle / f"{field.model_id}.parquet")
        for table in (csv, parquet):
            np.testing.assert_array_equal(table.density_kg_m3, density.ravel())
            np.testing.assert_array_equal(table.latitude, field.latitude_deg.ravel())
            np.testing.assert_array_equal(table.longitude, field.longitude_deg.ravel())
        record = workspace.history.details(str(field.run_id))
        for artifact in record["artifacts"]:
            path = Path(artifact["path"])
            assert file_sha256(path) == artifact["sha256"]
            if path.suffix == ".png":
                with Image.open(path) as image:
                    image.verify()
                    assert all(abs(dpi - 300) < 0.01 for dpi in image.info["dpi"])
    return {
        "bundle": bundle.name,
        "count": len(files),
        "summary": file_sha256(bundle / "summary.json"),
    }


def verify_paired_map(window: MainWindow) -> bool:
    left, right = window.map.canvas.figure.axes[:-1]
    assert [left.get_title(), right.get_title()] == ["NRLMSIS 2.1", "JB2008"]
    assert left.collections[0].get_cmap().name == right.collections[0].get_cmap().name == "jet"
    assert left.collections[0].norm is right.collections[0].norm
    return all(
        any(isinstance(artist, FeatureArtist) for artist in axis.collections)
        for axis in (left, right)
    )


def compute(window: MainWindow, root: Path, evidence: Path) -> dict[str, Any]:
    assert not list((root / "cache" / "model_results").glob("*.npz"))
    window.inputs.time.setDateTime(QDateTime.fromString(STAMP, Qt.DateFormat.ISODate))
    window.inputs.altitude.setValue(400)
    assert window.inputs.resolution.currentData() == 2
    first = window.inputs.entries[MODELS[0]]
    second = window.inputs.entries[MODELS[1]]
    first.mode.setCurrentIndex(first.mode.findData("database"))
    if not first.selected.isChecked():
        QTest.mouseClick(first.selected, LEFT)
    if not second.selected.isChecked():
        QTest.mouseClick(second.selected, LEFT, pos=QPoint(10, second.selected.height() // 2))
    if window.inputs.sync.isChecked():
        QTest.mouseClick(window.inputs.sync, LEFT, pos=QPoint(9, window.inputs.sync.height() // 2))
    assert not window.inputs.sync.isChecked()
    start = time.monotonic()
    click(window.inputs.start)
    idle(window)
    first_seconds = time.monotonic() - start
    results = verify_results(window, expected_status="success")
    assert "使用通过校验的本地 SET 快照" in window.log.toPlainText()
    coastlines = verify_paired_map(window)
    screenshots = [screenshot(window, evidence, "density-plate-carree")]
    task_id = str(results.records[0]["task_id"])

    window.map_options.projection.setCurrentIndex(1)
    window.map_options.manual.setChecked(True)
    window.map_options.minimum.setText("-11.3")
    window.map_options.maximum.setText("-10.8")
    window.map_options.applied.emit()
    window.show_page(window.comparison)
    pane = window.comparison
    assert pane.mode.count() == 4
    pane.canvas.draw()  # type: ignore[no-untyped-call]
    axis = cast(GeoAxes, pane.canvas.figure.axes[0])
    x, y = axis.transData.transform(axis.projection.transform_point(62, -16, ccrs.PlateCarree()))
    position = QPoint(
        round(x / pane.canvas.devicePixelRatioF()),
        round(pane.canvas.height() - y / pane.canvas.devicePixelRatioF()),
    )
    QTest.mouseClick(pane.canvas, LEFT, pos=position)
    assert "行 37，列 121" in pane.point.text(), pane.point.text()
    cells = [pane.point_table.item(i, 1) for i in range(2)]
    assert all(cell is not None for cell in cells)
    point = [float(cell.text()) for cell in cells if cell is not None]
    expected = [float(np.asarray(field.density_kg_m3)[37, 121]) for field in results.fields]
    np.testing.assert_allclose(point, expected, rtol=1e-12, atol=0)
    screenshots.append(screenshot(window, evidence, "comparison-robinson-point"))
    masks = []
    for index in range(1, 4):
        pane.mode.setCurrentIndex(index)
        assert "屏蔽 0 点" in pane.diagnostics.text()
        masks.append(pane.diagnostics.text())
        screenshots.append(screenshot(window, evidence, f"difference-{index}"))

    window.navigation.setCurrentRow(0)
    export = check_bundle(window, root / "exports", results)
    select_task(window, task_id)
    click(history_button(window, "运行详情"))
    idle(window)
    screenshots.append(screenshot(window, evidence, "history-original"))
    start = time.monotonic()
    click(history_button(window, "按原设置重跑"))
    idle(window)
    hit_seconds = time.monotonic() - start
    hits = verify_results(window, expected_status="cache_hit")
    assert all(
        second_run["request"]["rerun_of"] == str(original["run_id"])
        and second_run["request"]["driver_revision_changed"] is False
        for original, second_run in zip(results.records, hits.records, strict=True)
    )
    screenshots.append(screenshot(window, evidence, "cache-hit"))
    return {
        "task_id": task_id,
        "run_ids": [field.run_id for field in results.fields],
        "cache_task_id": str(hits.records[0]["task_id"]),
        "cache_run_ids": [field.run_id for field in hits.fields],
        "code": results.records[0]["git_commit"],
        "hashes": HASHES,
        "paired_jet_coastlines": coastlines,
        "modes": ("database/local only", "automatic/archived SET"),
        "utc": STAMP,
        "altitude_km": 400,
        "resolution_deg": 2,
        "shape": (91, 180),
        "row_column": [37, 121],
        "latitude_longitude": [-16, 62],
        "point_kg_m3": expected,
        "masked": masks,
        "first_seconds": first_seconds,
        "cache_seconds": hit_seconds,
        "export": export,
        "screenshots": screenshots,
    }


def reopen(window: MainWindow, evidence: Path) -> dict[str, Any]:
    before = json.loads((evidence / "compute.json").read_text())
    select_task(window, before["task_id"])
    click(history_button(window, "打开结果"))
    idle(window)
    result = verify_results(window, expected_status="success")
    assert [field.run_id for field in result.fields] == before["run_ids"]
    verify_paired_map(window)
    window.show_page(window.comparison)
    return {
        "task_id": before["task_id"],
        "run_ids": before["run_ids"],
        "screenshot": screenshot(window, evidence, "reopened-original"),
    }


def empty(window: MainWindow, evidence: Path, requests: list[str]) -> dict[str, Any]:
    window.show_page(window.overview)
    idle(window)
    assert "库为空" in window.overview.message.text()
    screenshots = [screenshot(window, evidence, "empty-overview")]
    window.navigation.setCurrentRow(0)
    window.inputs.time.setDateTime(QDateTime.fromString(STAMP, Qt.DateFormat.ISODate))
    selected = window.inputs.entries["nrlmsis21"]
    selected.mode.setCurrentIndex(selected.mode.findData("database"))
    window.inputs.sync.setChecked(False)
    click(window.inputs.start)
    wait_for(lambda: window.worker is None)
    assert "missing" in window.log.toPlainText() and "F10.7" in window.log.toPlainText()
    screenshots.append(screenshot(window, evidence, "missing-drivers"))
    window.show_page(window.sync_page)
    idle(window)
    page = window.sync_page
    page.select_product("gfz", "Kp")
    page.period.start.setDateTime(QDateTime.fromString(STAMP, Qt.DateFormat.ISODate))
    page.period.end.setDateTime(QDateTime.fromString("2025-01-01T15:00:00Z", Qt.DateFormat.ISODate))
    click(page.backfill)
    wait_for(lambda: window.worker is None)
    assert (
        "missing" in page.result.toPlainText()
        and "acceptance network offline" in page.result.toPlainText()
    )
    assert len(requests) == 1
    screenshots.append(screenshot(window, evidence, "sync-offline"))
    page.jobs.selectRow(0)
    click(page.retry)
    wait_for(lambda: len(requests) == 2)
    click(window.cancel_button)
    assert "正在取消" in window.status.text()
    wait_for(lambda: window.worker is None)
    assert window.status.text() == "已取消"
    workspace = window.workspace
    assert workspace is not None
    statuses = workspace.data.jobs().drop_duplicates("job_id").status.tolist()
    assert statuses == ["cancelled", "failed"]
    screenshots.append(screenshot(window, evidence, "sync-cancelled"))
    return {
        "screenshots": screenshots,
        "blocked_requests": requests,
        "status": window.status.text(),
        "download_statuses": statuses,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("compute", "reopen", "empty"))
    parser.add_argument("--data-root", type=Path, required=True)
    args = parser.parse_args()
    root = args.data_root.resolve()
    evidence = root / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    app = QApplication(["ThermoDensity Studio"])
    assert app.platformName() == "cocoa", (
        f"Native acceptance requires Cocoa, got {app.platformName()}"
    )
    preferences = DesktopPreferences(
        QSettings(str(root / "evidence" / "desktop.ini"), QSettings.Format.IniFormat)
    )
    requests: list[str] = []

    def offline(_client: httpx.Client, request: httpx.Request, **kwargs: Any) -> None:
        requests.append(str(request.url))
        time.sleep(0.45)
        raise httpx.ConnectError("acceptance network offline")

    window = MainWindow(AppSettings(data_root=root, sync_max_attempts=1), preferences)
    window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    window.show()
    try:
        idle(window)
        with patch.object(httpx.Client, "send", offline):
            if args.mode == "compute":
                record = compute(window, root, evidence)
                assert not requests, requests
            elif args.mode == "reopen":
                record = reopen(window, evidence)
                assert not requests, requests
            else:
                record = empty(window, evidence, requests)
        record["platform"] = app.platformName()
        (evidence / (args.mode + ".json")).write_text(
            json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(json.dumps(record, indent=2, ensure_ascii=False))
    finally:
        window.close()
        QTest.qWait(250)


if __name__ == "__main__":
    main()
