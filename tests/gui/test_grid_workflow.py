"""Offscreen desktop workflow using a deliberately slow synthetic adapter."""

import json
import time
from pathlib import Path

import cartopy
import numpy as np
import pytest
from matplotlib.backend_bases import MouseEvent
from PySide6.QtCore import QCoreApplication, QDateTime, QEvent, QSettings, Qt, QTimer
from PySide6.QtWidgets import QApplication

from thermodensity.core.config import AppSettings
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.schemas import DensityField, DriverMode
from thermodensity.data.types import TimeWindow, parse_utc
from thermodensity.gui.main_window import MainWindow
from thermodensity.gui.preferences import DesktopPreferences
from thermodensity.models.base import DriverRequirement, ModelMetadata, ValidationReport
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.registry import ModelRegistry
from thermodensity.services.desktop_workspace import DesktopWorkspace
from thermodensity.visualization.density_map import draw_map, nearest_grid_point, write_png

TIME = "2025-01-01T12:00:00Z"


class ExampleAdapter:
    def __init__(self, name):
        self.calls = 0
        self.fail = False
        self.warnings = ()
        self.metadata = ModelMetadata(
            name,
            name,
            "1",
            None,
            "synthetic fixture",
            "synthetic fixture",
            (90, 700),
            (DriverRequirement("flux", "sfu", "fixture", lambda stamp: (stamp,), 1, 500),),
            frozenset(DriverMode),
        )

    def get_metadata(self):
        return self.metadata

    def calculate(self, request, drivers):
        self.calls += 1
        time.sleep(0.08)
        if self.fail:
            raise ValueError("simulated kernel error")
        return DensityField(
            request,
            "1",
            1.0e-12
            + request.latitude_deg * 1.0e-15
            + request.longitude_deg * 1.0e-16
            + drivers.values["flux"] * 1.0e-16,
        )

    def validate_inputs(self, request, drivers):
        return ValidationReport(warnings=self.warnings)


class RecordedProvider:
    def __init__(self, flux, modes):
        self.flux = flux
        self.modes = modes

    def resolve(self, request, metadata):
        from dataclasses import replace

        self.modes.append(request.driver_mode)
        resolved = DriverResolver({}).resolve(
            metadata,
            replace_mode(request),
            {"flux": ManualValue(self.flux, "sfu", request.time_utc)},
        )
        return replace(resolved, mode=request.driver_mode, provider_id=str(request.driver_mode))


def replace_mode(request):
    from thermodensity.core.schemas import SimulationRequest

    return SimulationRequest(
        model=request.model,
        time=request.time_utc,
        altitude_km=request.altitude_km,
        latitude=request.latitude_deg,
        longitude=request.longitude_deg,
        driver_mode="manual",
    )


def pump_until(app, test, timeout=15):
    expires = time.monotonic() + timeout
    while not test():
        app.processEvents()
        time.sleep(0.003)
        if time.monotonic() >= expires:
            pytest.fail("Qt operation did not complete")
    app.processEvents()


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    left, right = ExampleAdapter("first"), ExampleAdapter("second")
    modes = []
    initializer = DesktopWorkspace.open

    def open_workspace(settings):
        workspace = initializer(settings)
        workspace.simulation.models.registry = ModelRegistry([left, right])
        workspace.simulation.models.resolver = DriverResolver(
            {
                ("first", DriverMode.DATABASE): RecordedProvider(10, modes),
                ("second", DriverMode.AUTOMATIC): RecordedProvider(20, modes),
            }
        )
        return workspace

    monkeypatch.setattr(DesktopWorkspace, "open", open_workspace)
    settings = AppSettings(data_root=tmp_path / "data")
    preferences = DesktopPreferences(
        QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    )
    windows = []

    def create_window():
        window = MainWindow(settings, preferences)
        windows.append(window)
        window.show()
        pump_until(app, lambda: window.worker is None)
        window.inputs.time.setDateTime(QDateTime.fromString(TIME, Qt.DateFormat.ISODate))
        window.inputs.resolution.setCurrentIndex(0)
        return window

    yield app, create_window, left, right, modes
    for window in windows:
        window.close()
        pump_until(app, lambda window=window: window.worker is None)
        window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_mixed_modes_map_export_history_and_cache(desktop, tmp_path):
    app, create_window, left, right, modes = desktop
    window = create_window()
    entries = window.inputs.entries
    entries["first"].mode.setCurrentIndex(entries["first"].mode.findData("database"))
    entries["second"].selected.setChecked(True)
    window.inputs.sync.setChecked(False)
    timer_ticks = []
    timer = QTimer()
    timer.timeout.connect(lambda: timer_ticks.append(1) if left.calls else None)
    timer.start(10)
    window.inputs.start.click()
    pump_until(app, lambda: window.worker is None)
    timer.stop()
    assert timer_ticks
    assert modes == [DriverMode.DATABASE, DriverMode.AUTOMATIC]
    results = window.results
    assert [field.request.shape for field in results.fields] == [(37, 72)] * 2
    assert results.records[0]["request"]["synchronize"] is False
    paired = window.map.canvas.figure.axes[:-1]
    assert [axis.get_title() for axis in paired] == ["first", "second"]
    meshes = [axis.collections[0] for axis in paired]
    assert [mesh.get_cmap().name for mesh in meshes] == ["jet", "jet"]
    assert meshes[0].norm is meshes[1].norm

    window.map.mode.setCurrentIndex(window.map.mode.findText("second"))
    assert [axis.get_title() for axis in window.map.canvas.figure.axes[:-1]] == ["second"]
    window.map.mode.setCurrentIndex(0)

    window.map_options.projection.setCurrentIndex(1)
    window.map_options.applied.emit()
    window.map.canvas.draw()
    axis = window.map.canvas.figure.axes[0]
    import cartopy.crs as ccrs

    xy = axis.projection.transform_point(60, -15, ccrs.PlateCarree())
    x, y = axis.transData.transform(xy)
    canvas = window.map.canvas
    event = MouseEvent("button_press_event", canvas, x, y, button=1)
    canvas.callbacks.process("button_press_event", event)
    assert "行 15，列 48" in window.map.point.text()
    expected = np.asarray(results.fields[0].density_kg_m3)[15, 48]
    assert window.map.point_table.item(0, 1).text() == f"{expected:.12e}"
    assert window.map.point_table.rowCount() == 2
    points = window.map.point.text()
    canvas.callbacks.process("button_press_event", MouseEvent("button_press_event", canvas, 0, 0))
    assert window.map.point.text() == points
    window.navigation.setCurrentRow(1)
    for index in range(4):
        window.comparison.mode.setCurrentIndex(index)
        assert window.comparison.canvas.figure.axes

    count = left.calls + right.calls
    window.export_results(tmp_path / "exports")
    pump_until(app, lambda: window.worker is None)
    summary = next((tmp_path / "exports").glob("*/summary.json"))
    assert len(json.loads(summary.read_text())["files"]) == 13
    assert left.calls + right.calls == count
    ids = tuple(field.run_id for field in results.fields)
    window.close()

    reopened = create_window()
    reopened.navigation.setCurrentRow(3)
    pump_until(app, lambda: reopened.worker is None)
    reopened.history.table.selectAll()
    reopened.history.reopen.emit()
    pump_until(app, lambda: reopened.worker is None)
    assert tuple(field.run_id for field in reopened.results.fields) == ids
    assert len(reopened.map.canvas.figure.axes) == 3
    reopened.navigation.setCurrentRow(3)
    pump_until(app, lambda: reopened.worker is None)
    reopened.history.table.selectAll()
    reopened.history.rerun.emit()
    pump_until(app, lambda: reopened.worker is None)
    assert [row["status"] for row in reopened.results.records] == ["cache_hit", "cache_hit"]
    assert [row["request"]["rerun_of"] for row in reopened.results.records] == list(ids)
    assert left.calls + right.calls == count


def test_fixed_location_time_series_runs_in_background_and_updates_chart(desktop):
    app, create_window, left, _right, modes = desktop
    window = create_window()
    window.inputs.output.setCurrentIndex(window.inputs.output.findData("time_series"))
    window.inputs.series_end.setDateTime(
        QDateTime.fromString("2025-01-01T15:00:00Z", Qt.DateFormat.ISODate)
    )
    window.inputs.series_step.setValue(1)
    window.inputs.latitude.setValue(31.2304)
    window.inputs.longitude.setValue(121.4737)
    entries = window.inputs.entries
    entries["first"].mode.setCurrentIndex(entries["first"].mode.findData("database"))
    window.inputs.sync.setChecked(False)
    timer_ticks = []
    timer = QTimer()
    timer.timeout.connect(lambda: timer_ticks.append(1) if left.calls else None)
    timer.start(10)

    window.inputs.start.click()
    pump_until(app, lambda: window.worker is None)
    timer.stop()

    assert timer_ticks
    assert modes == [DriverMode.DATABASE]
    results = window.time_series_results
    assert results is not None
    assert results.fields[0].request.shape == (4,)
    np.testing.assert_array_equal(results.fields[0].latitude_deg, np.full(4, 31.2304))
    np.testing.assert_array_equal(results.fields[0].longitude_deg, np.full(4, 121.4737))
    axis = window.time_series.canvas.figure.axes[0]
    assert len(axis.lines) == 1
    assert axis.get_ylabel() == "Mass density [kg m⁻³]"
    assert not window.map_options.isVisible()
    assert not window.export_button.isEnabled()
    assert len(results.records[0]["request"]["time_utc"]) == 4


def test_manual_validation_partial_failure_and_cancellation(desktop, tmp_path: Path):
    app, create_window, left, right, _modes = desktop
    window = create_window()
    entries = window.inputs.entries
    entries["first"].mode.setCurrentIndex(entries["first"].mode.findData("manual"))
    window.inputs.altitude.setValue(80)
    window.inputs.start.click()
    assert "允许范围" in window.status.text()
    window.inputs.altitude.setValue(400)
    path = tmp_path / "drives.json"
    window.inputs.manual_path = path
    path.write_text(json.dumps({"first": {"flux": {"values": 10, "unit": "K", "time_tags": TIME}}}))
    window.inputs.preview.click()
    pump_until(app, lambda: window.worker is None)
    assert "sfu" in window.log.toPlainText()

    path.write_text(
        json.dumps({"first": {"flux": {"values": 10, "unit": "sfu", "time_tags": TIME}}})
    )
    entries["second"].selected.setChecked(True)
    right.fail = True
    window.inputs.start.click()
    pump_until(app, lambda: window.worker is None)
    assert "simulated kernel error" in window.status.text()
    assert [field.model_id for field in window.results.fields] == ["first"]
    original = window.results.records[0]
    assert original["inputs"][0]["source_records"][0]["file_hash"]
    records = window.workspace.history.list_runs(task=str(original["task_id"]))
    assert {row["status"] for row in records} == {"success", "failed"}

    right.fail = False
    window.inputs.start.click()
    pump_until(app, lambda: right.calls == 2)
    assert window._simulation_task is not None
    task = window._simulation_task
    window.cancel_button.click()
    assert "正在取消" in window.status.text()
    pump_until(app, lambda: window.worker is None)
    assert "已取消" in window.status.text()
    assert task.snapshot.stage == "cancelled"
    assert [field.model_id for field in window.results.fields] == ["first"]
    records = window.workspace.history.list_runs(task=str(window.results.records[0]["task_id"]))
    assert {row["status"] for row in records} == {"cache_hit", "cancelled"}


def test_overview_shows_warnings_with_run_errors_and_download_failures(desktop):
    app, create_window, left, right, _modes = desktop
    window = create_window()
    window.inputs.entries["first"].mode.setCurrentIndex(
        window.inputs.entries["first"].mode.findData("database")
    )
    window.inputs.entries["second"].selected.setChecked(True)
    right.fail = True
    for adapter in (left, right):
        adapter.warnings = (f"{adapter.metadata.model_id} fixture warning",)
    window.inputs.start.click()
    pump_until(app, lambda: window.worker is None)

    data = window.workspace.data
    period = TimeWindow(parse_utc(TIME), parse_utc("2025-01-02T00:00:00Z"))
    job = data.repository.start_job(data.products[0], period, period.start)
    data.repository.fail_job(job, period.end, 1, "fixture download failure")
    window.show_page(window.overview)
    pump_until(app, lambda: window.worker is None)
    lines = window.overview.recent.toPlainText().splitlines()
    success = next(i for i, line in enumerate(lines) if "first · success" in line)
    failure = next(i for i, line in enumerate(lines) if "second · failed" in line)
    assert "警告：first fixture warning" in lines[success + 1]
    assert "simulated kernel error" in lines[failure]
    assert "警告：second fixture warning" in lines[failure + 1]
    assert any("fixture download failure" in line for line in lines)


def test_initial_utc_leaves_observation_window_for_nrlmsis():
    from datetime import UTC, datetime, timedelta

    from thermodensity.data.types import parse_utc
    from thermodensity.gui.pages.simulation import SimulationInputs
    from thermodensity.gui.widgets.inputs import utc_text
    from thermodensity.models.nrlmsis21 import flux_window

    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    inputs = SimulationInputs()
    stamp = parse_utc(utc_text(inputs.time))
    assert stamp.hour == 12
    assert today - timedelta(days=3) <= max(flux_window(stamp)) < today
    assert not inputs.allow_predicted.isChecked()


def test_corrupt_coastline_degrades_to_graticule_and_png(tmp_path, monkeypatch):
    relative = Path("shapefiles/natural_earth/physical")
    for option in ("pre_existing_data_dir", "data_dir", "repo_data_dir"):
        root = tmp_path / option
        directory = root / relative
        directory.mkdir(parents=True)
        for suffix in (".shp", ".shx", ".dbf"):
            (directory / f"ne_110m_coastline{suffix}").write_bytes(b"corrupt map fixture")
        monkeypatch.setitem(cartopy.config, option, root)

    request = GridRequest("fixture", TIME, 400, GlobalGrid(5), driver_mode="manual")
    field = DensityField(request.field_request(), "1", np.full(request.grid.shape, 1e-12))
    figure, warnings = draw_map(request, [field])
    assert len(figure.axes) == 2
    assert any("unreadable" in warning for warning in warnings)
    assert any("Graticule shown offline" in warning for warning in warnings)
    assert nearest_grid_point(request.grid, 0, 0) is not None
    output = tmp_path / "degraded.png"
    written = write_png(output, request, [field], {"fixture": "synthetic"})
    assert output.is_file() and written == warnings


def test_history_selection_validates_legacy_rows_before_sorting(desktop):
    from thermodensity.gui.pages.history import HistoryPage

    page = HistoryPage()

    def row(run_id, task_id, started):
        return {
            "model_name": "fixture",
            "time_utc": parse_utc(TIME),
            "altitude_km": 400,
            "driver_mode": "manual",
            "status": "success",
            "task_id": task_id,
            "run_id": run_id,
            "started_at_utc": started,
        }

    page.show_runs([row("old-a", None, None), row("old-b", None, None)])
    page.table.selectAll()
    with pytest.raises(ValueError, match="同一任务"):
        page.selection()
    page.show_runs([row("old", None, None), row("new", None, parse_utc(TIME))])
    page.table.selectAll()
    with pytest.raises(ValueError, match="同一任务"):
        page.selection()
    page.table.clearSelection()
    page.table.selectRow(0)
    assert page.selection() == ("old",)
    page.show_runs(
        [
            row("later", "task", parse_utc("2025-01-01T12:00:01Z")),
            row("earlier", "task", parse_utc(TIME)),
        ]
    )
    page.table.selectAll()
    assert page.selection() == ("earlier", "later")
    page.close()
