"""Desktop workflow coordinator. Widget changes run on the main Qt thread."""

import logging
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from threading import Event
from typing import Any

from PySide6.QtCore import Slot
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QListWidget,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from thermodensity import APP_NAME, __version__
from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import SimulationCancelled, ThermoDensityError
from thermodensity.core.grid import GridRequest
from thermodensity.core.operation import operation_context
from thermodensity.data.synchronization import SyncMode, SyncResult
from thermodensity.data.types import Product, TimeWindow, parse_utc
from thermodensity.gui.pages.data_center import BrowsePage, OverviewPage, SyncPage
from thermodensity.gui.pages.history import HistoryPage
from thermodensity.gui.pages.models import ModelsPage
from thermodensity.gui.pages.simulation import SimulationInputs, prepare_manual
from thermodensity.gui.preferences import DesktopPreferences
from thermodensity.gui.widgets.inputs import label, text_box, utc_text
from thermodensity.gui.widgets.maps import GridResults, MapOptions, MapPane, MapStyle
from thermodensity.gui.widgets.time_series import TimeSeriesPane, TimeSeriesResults
from thermodensity.services.desktop_workspace import DesktopWorkspace
from thermodensity.services.simulation_service import ManualDriversByModel
from thermodensity.workers.compute_worker import Progress, SimulationTask
from thermodensity.workers.qt_worker import DesktopWorker, Operation

logger = logging.getLogger(__name__)
STAGES = {
    "resolving_drivers": "解析驱动",
    "checking_database": "检查本地库覆盖与缺口",
    "synchronizing": "检查覆盖并按需同步",
    "checking_cache": "核对缓存",
    "computing": "计算网格",
    "publishing": "保存网格",
    "cache_hit": "缓存命中",
    "model_completed": "模型完成",
    "completed": "计算完成",
    "failed": "计算失败",
    "cancelled": "已取消",
}


class MainWindow(QMainWindow):
    def __init__(
        self, settings: AppSettings, preferences: DesktopPreferences | None = None
    ) -> None:
        super().__init__()
        self.settings = settings
        self.preferences = preferences or DesktopPreferences()
        self.workspace: DesktopWorkspace | None = None
        self.worker: DesktopWorker | None = None
        self._simulation_task: SimulationTask | None = None
        self._completion: Callable[[Any], None] | None = None
        self._closing = False
        self._cancelling = False
        self._last_progress = ""
        self._task_label = ""
        self.results: GridResults | None = None
        self.time_series_results: TimeSeriesResults | None = None
        self.map_style = MapStyle()
        self.setWindowTitle(APP_NAME)
        self.resize(1370, 900)

        panel = QWidget(self)
        outer = QVBoxLayout(panel)
        top = QHBoxLayout()
        self.root_label = label(str(settings.data_root))
        self.log_label = label(str(settings.log_dir))
        self.log_label.setWordWrap(False)
        self.log_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.log_label.setToolTip(str(settings.log_dir))
        self.change_root = QPushButton("切换数据目录…")
        self.change_root.clicked.connect(self._choose_root)
        self.change_root.setEnabled(not self.preferences.root_pinned)
        if self.preferences.root_pinned:
            self.change_root.setToolTip("此会话由 THERMODENSITY_DATA_ROOT 指定数据根")
        for widget in (label(__version__), self.root_label, self.change_root):
            top.addWidget(widget)
        top.setStretch(1, 1)
        outer.addLayout(top)
        main = QHBoxLayout()
        self.navigation = QListWidget()
        self.navigation.setFixedWidth(146)
        self.navigation.setSpacing(1)
        self.navigation.setStyleSheet("QListWidget::item { padding: 6px; }")
        self.stack = QStackedWidget()
        main.addWidget(self.navigation)
        main.addWidget(self.stack, 1)
        outer.addLayout(main, 1)

        self.inputs = SimulationInputs()
        self.inputs.start_requested.connect(self.start_simulation)
        self.inputs.output_changed.connect(self._simulation_output_changed)
        self.inputs.preview.clicked.connect(self.preview_manual)
        scroller = QScrollArea()
        scroller.setWidgetResizable(True)
        scroller.setMinimumWidth(300)
        scroller.setWidget(self.inputs)
        input_side = QWidget()
        input_layout = QVBoxLayout(input_side)
        input_layout.setContentsMargins(0, 0, 0, 0)
        input_layout.addWidget(scroller, 1)
        input_layout.addWidget(self.inputs.start)
        self.map_options = MapOptions()
        self.map_options.applied.connect(self._apply_map_style)
        self.map = MapPane()
        self.time_series = TimeSeriesPane()
        self.result_stack = QStackedWidget()
        self.result_stack.addWidget(self.map)
        self.result_stack.addWidget(self.time_series)
        self.export_button = QPushButton("导出当前结果…")
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self._choose_export)
        result_side = QWidget()
        result_layout = QVBoxLayout(result_side)
        result_layout.addWidget(self.map_options)
        result_layout.addWidget(self.result_stack, 1)
        result_layout.addWidget(self.export_button)
        simulation = QSplitter()
        simulation.addWidget(input_side)
        simulation.addWidget(result_side)
        simulation.setStretchFactor(1, 1)
        simulation.setSizes([380, 830])
        self.comparison = MapPane(comparison=True)
        self.history = HistoryPage()
        self.history.refresh.connect(self.refresh_history)
        self.history.inspect.connect(lambda: self.history_action("inspect"))
        self.history.reopen.connect(lambda: self.history_action("open"))
        self.history.rerun.connect(lambda: self.history_action("rerun"))
        self.models = ModelsPage()
        self.models.changed.connect(self._model_enabled)

        self.overview = OverviewPage()
        self.overview.refresh.connect(self.refresh_overview)
        self.browse_page = BrowsePage()
        self.browse_page.browse.connect(self.browse_observations)
        self.browse_page.export.connect(self._choose_observation_export)
        self.sync_page = SyncPage()
        self.sync_page.synchronize.connect(self.sync_observations)
        self.sync_page.retry_failed.connect(self.retry_download)
        self.sync_page.refresh.connect(self.refresh_downloads)
        self.sync_page.global_setting.connect(self.preferences.set_auto_sync)
        self.sync_page.source_setting.connect(self._source_enabled)
        self.inputs.prepare_set_requested.connect(self._prepare_set)

        self._add_page("密度模拟", simulation)
        self._add_page("多模型比较", self.comparison)
        self._add_page("模型管理", self.models)
        self._add_page("运行历史", self.history)
        self._add_page("总览", self.overview)
        self._add_page("环境数据浏览", self.browse_page)
        self._add_page("数据源与同步", self.sync_page)
        self.navigation.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.navigation.currentRowChanged.connect(self._page_changed)
        self.navigation.setCurrentRow(0)
        self._simulation_output_changed()

        controls = QHBoxLayout()
        self.status = label("正在打开数据目录")
        self.status.setObjectName("taskStatus")
        self.progress = QProgressBar()
        self.cancel_button = QPushButton("取消当前任务")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self._request_cancel)
        controls.addWidget(self.status, 2)
        controls.addWidget(self.progress, 1)
        controls.addWidget(self.cancel_button)
        outer.addLayout(controls)
        self.log = text_box()
        self.log.setMaximumHeight(98)
        self.log.document().setMaximumBlockCount(750)
        outer.addWidget(self.log)
        self.statusBar().addWidget(self.log_label, 1)
        self.setCentralWidget(panel)
        self._open_workspace(settings)

    def _add_page(self, title: str, widget: QWidget) -> None:
        self.navigation.addItem(title)
        self.stack.addWidget(widget)

    def show_page(self, page: QWidget) -> None:
        self.navigation.setCurrentRow(self.stack.indexOf(page))

    def _page_changed(self, index: int) -> None:
        if self.worker is not None:
            return
        page = self.stack.widget(index)
        if page is self.history:
            self.refresh_history()
        elif page is self.overview:
            self.refresh_overview()
        elif page is self.sync_page:
            self.refresh_downloads()

    def _open_workspace(self, settings: AppSettings) -> None:
        self._start(
            "打开工作区",
            lambda _report, _cancel: DesktopWorkspace.open(settings),
            self._workspace_ready,
        )

    def _workspace_ready(self, workspace: DesktopWorkspace) -> None:
        logger.info("Desktop window opened (%s)", __version__)
        previous = self.workspace
        self.workspace = workspace
        if previous is not None:
            previous.close()
        self.settings = workspace.settings
        self.root_label.setText(str(self.settings.data_root))
        self.log_label.setText(str(self.settings.log_dir))
        self.log_label.setToolTip(str(self.settings.log_dir))
        if not self.preferences.root_pinned:
            self.preferences.set_data_root(self.settings.data_root)
        self.history.show_runs([])
        self.history.details.clear()
        self._show_results(None)
        self._show_time_series_results(None)
        metadata = workspace.simulation.models.registry.metadata()
        disabled = self.preferences.disabled("models")
        self.models.set_models(metadata, disabled)
        self.inputs.reset_models(metadata, disabled)
        self.history.set_models(metadata)
        products = workspace.data.products
        self.browse_page.set_products(products)
        self.sync_page.set_products(
            products, self.preferences.disabled("sources"), self.preferences.auto_sync
        )
        self.log.appendPlainText("工作区已就绪，可运行模拟或查询历史")

    def _choose_root(self) -> None:
        if self.worker is not None or self.preferences.root_pinned:
            return
        folder = QFileDialog.getExistingDirectory(
            self, "选择本地数据根目录", str(self.settings.data_root)
        )
        if folder:
            self._open_workspace(
                AppSettings.model_validate(
                    {**self.settings.model_dump(), "data_root": Path(folder)}
                )
            )

    def _model_enabled(self, model: str, enabled: bool) -> None:
        self.preferences.set_enabled("models", model, enabled)
        self.inputs.reset_models(
            tuple(self.inputs.metadata.values()), self.preferences.disabled("models")
        )

    def _start(
        self,
        title: str,
        operation: Operation,
        complete: Callable[[Any], None],
        *,
        cancellable: bool = False,
    ) -> None:
        if self.worker is not None or self._closing:
            return
        self._last_progress = ""
        self._task_label = title
        self._cancelling = False
        self.status.setText(title)
        self.log.appendPlainText(title)
        self.progress.setRange(0, 0)
        self.inputs.setEnabled(False)
        self.inputs.start.setEnabled(False)
        self.models.setEnabled(False)
        self.browse_page.setEnabled(False)
        self.sync_page.setEnabled(False)
        self.change_root.setEnabled(False)
        self.export_button.setEnabled(False)
        self.map_options.setEnabled(False)
        self.cancel_button.setEnabled(cancellable)
        self._completion = complete
        worker = DesktopWorker(operation, self)
        self.worker = worker
        worker.progress.connect(self._progress)
        worker.finished.connect(self._finished)
        worker.start()

    @Slot(object)
    def _progress(self, event: object) -> None:
        if self.sender() is not self.worker:
            return
        if isinstance(event, SimulationTask):
            self._simulation_task = event
            if self._cancelling:
                event.cancel()
            return
        if isinstance(event, Progress):
            message = STAGES.get(event.stage, event.stage)
            if event.model:
                message += f" · {event.model}"
            self.progress.setRange(0, event.total)
            self.progress.setValue(event.completed)
        else:
            message = str(event)
        if not self._cancelling:
            self.status.setText(message)
        if message != self._last_progress:
            self.log.appendPlainText(message)
            self._last_progress = message

    def _request_cancel(self) -> None:
        if self.worker is not None and self.cancel_button.isEnabled():
            self._cancelling = True
            self.status.setText("正在取消，等待当前步骤结束")
            self.log.appendPlainText(self.status.text())
            self.cancel_button.setEnabled(False)
            if self._simulation_task is not None:
                self._simulation_task.cancel()
            self.worker.request_cancel()

    @Slot()
    def _finished(self) -> None:
        worker = self.worker
        if worker is None or self.sender() is not worker:
            return
        complete, self._completion = self._completion, None
        self.worker = None
        self._simulation_task = None
        worker.deleteLater()
        if self._closing:
            if isinstance(worker.value, DesktopWorkspace):
                logger.info("Desktop window opened (%s)", __version__)
            self.close()
            return
        self.progress.setRange(0, 1)
        self.progress.setValue(1 if worker.error is None else 0)
        self.status.setText(f"{self._task_label} · 完成")
        self.cancel_button.setEnabled(False)
        self.change_root.setEnabled(not self.preferences.root_pinned)
        ready = self.workspace is not None or isinstance(worker.value, DesktopWorkspace)
        self.inputs.setEnabled(ready)
        self.inputs.start.setEnabled(ready)
        self.models.setEnabled(ready)
        self.browse_page.setEnabled(ready)
        self.sync_page.setEnabled(ready)
        self.map_options.setEnabled(True)
        self._update_result_controls()
        try:
            if worker.error is not None:
                self._error(worker.error)
            elif complete is not None:
                complete(worker.value)
        except (OSError, ValueError, ThermoDensityError) as error:
            self._error(error)

    def _error(self, error: Exception) -> None:
        info = "已取消" if isinstance(error, SimulationCancelled) else f"失败 · {error}"
        run_id = getattr(error, "run_id", None)
        if run_id:
            info += f" · 运行 {run_id}"
        self.status.setText(info.splitlines()[0][:200])
        if "jb2008/" in info and ("missing" in info or "Database" in info):
            self.log.appendPlainText("模拟页可打开 SET 历史数据准备入口。")
        self.log.appendPlainText(info)
        if len(info) > 200:
            self.log.appendPlainText("可在日志中滚动查看完整详情")
        logger.info("%s", info)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.worker is None:
            if self.workspace is not None:
                self.workspace.close()
                self.workspace = None
            event.accept()
            return
        self._closing = True
        self._request_cancel()
        self.status.setText("等待后台任务结束后关闭")
        event.ignore()

    def _show_results(self, results: GridResults | None) -> None:
        self.results = results
        self.map.set_results(results)
        self.comparison.set_results(results)
        self._update_result_controls()

    def _show_time_series_results(self, results: TimeSeriesResults | None) -> None:
        self.time_series_results = results
        self.time_series.set_results(results)
        self._update_result_controls()

    def _simulation_output_changed(self) -> None:
        series = self.inputs.is_time_series
        self.result_stack.setCurrentWidget(self.time_series if series else self.map)
        self.map_options.setVisible(not series)
        self._update_result_controls()

    def _update_result_controls(self) -> None:
        self.export_button.setEnabled(
            not self.inputs.is_time_series and self.results is not None and self.worker is None
        )

    def _apply_map_style(self) -> None:
        try:
            style = self.map_options.selected_style()
        except ValueError as error:
            self._error(error)
            return
        self.map_style = style
        self.map.set_style(style)
        self.comparison.set_style(style)

    def _choose_export(self) -> None:
        if self.workspace is None or self.results is None or self.worker is not None:
            return
        folder = QFileDialog.getExistingDirectory(
            self, "选择导出目录", str(self.settings.data_root / "exports")
        )
        if folder:
            self.export_results(Path(folder))

    def export_results(self, directory: Path) -> None:
        workspace, results, style = self.workspace, self.results, self.map_style
        if workspace is not None and results is not None:
            self._start(
                "导出 NetCDF / CSV / Parquet / 300 dpi PNG / JSON",
                lambda report, _cancel: workspace.export.export(
                    results.fields,
                    directory,
                    scale=style.scale,
                    projection=style.projection,
                    color_limits=style.limits,
                    progress=report,
                ),
                lambda path: self.log.appendPlainText(f"导出位置 {path}"),
            )

    def preview_manual(self) -> None:
        workspace = self.workspace
        if workspace is None or self.worker is not None:
            return
        try:
            requests = (
                self.inputs.series_requests(False, manual_only=True)
                if self.inputs.is_time_series
                else self.inputs.requests(False, manual_only=True)
            )
        except ValueError as error:
            self._error(error)
            return
        path = self.inputs.manual_path
        self._start(
            "校验 Manual 文件",
            lambda _report, _cancel: prepare_manual(workspace.simulation.models, requests, path)[1],
            self._preview_result,
        )

    def _preview_result(self, preview: str) -> None:
        self.log.appendPlainText(preview)
        self.inputs.manual_label.setToolTip(preview)

    def start_simulation(self) -> None:
        workspace = self.workspace
        if workspace is None or self.worker is not None:
            return
        if self.inputs.is_time_series:
            self.start_time_series()
            return
        try:
            requests = self.inputs.requests(self._database_sync_allowed())
        except ValueError as error:
            self._error(error)
            return
        path = self.inputs.manual_path
        self._show_results(None)

        def run(
            report: Callable[[object], None], cancelled: Event
        ) -> tuple[GridResults, Exception | None]:
            manual, _ = prepare_manual(workspace.simulation.models, requests, path)
            return self._execute(workspace, requests, manual, {}, report, cancelled)

        self._start("全球密度模拟", run, self._simulation_done, cancellable=True)

    def start_time_series(self) -> None:
        workspace = self.workspace
        if workspace is None or self.worker is not None:
            return
        try:
            requests = self.inputs.series_requests(self._database_sync_allowed())
        except ValueError as error:
            self._error(error)
            return
        path = self.inputs.manual_path
        self._show_time_series_results(None)

        def run(
            report: Callable[[object], None], cancelled: Event
        ) -> tuple[TimeSeriesResults, Exception | None]:
            manual, _ = prepare_manual(workspace.simulation.models, requests, path)
            task = workspace.time_series.create_task(
                requests, manual, progress=report, cancellation=cancelled
            )
            report(task)
            error = None
            try:
                with operation_context(report, cancelled):
                    if cancelled.is_set():
                        task.cancel()
                    task.run()
            except Exception as failure:
                error = failure
            fields = task.completed_fields
            records = tuple(workspace.history.details(str(field.run_id)) for field in fields)
            return TimeSeriesResults(fields, records), error

        self._start("定点密度时间序列", run, self._time_series_done, cancellable=True)

    def _time_series_done(self, outcome: tuple[TimeSeriesResults, Exception | None]) -> None:
        results, error = outcome
        if results.fields:
            self._show_time_series_results(results)
            self.navigation.setCurrentRow(0)
            for record in results.records:
                self.log.appendPlainText(
                    f"{record['model_id']} · {record['status']} · {record['provider_id']} "
                    f"· 运行 {record['run_id']}"
                )
        if error is not None:
            self._error(error)

    @staticmethod
    def _execute(
        workspace: DesktopWorkspace,
        requests: list[GridRequest],
        manual: ManualDriversByModel,
        parents: dict[str, str],
        report: Callable[[object], None],
        cancelled: Event,
    ) -> tuple[GridResults, Exception | None]:
        task = workspace.simulation.create_task(
            requests, manual, progress=report, parents=parents, cancellation=cancelled
        )
        report(task)
        error = None
        try:
            with operation_context(report, cancelled):
                if cancelled.is_set():
                    task.cancel()
                task.run()
        except Exception as failure:
            error = failure
        fields = task.completed_fields
        records = tuple(workspace.history.details(str(field.run_id)) for field in fields)
        return GridResults(fields, records), error

    def _simulation_done(self, outcome: tuple[GridResults, Exception | None]) -> None:
        results, error = outcome
        if results.fields:
            self.inputs.output.setCurrentIndex(self.inputs.output.findData("global_grid"))
            self._show_results(results)
            self.navigation.setCurrentRow(0)
            for record in results.records:
                self.log.appendPlainText(
                    f"{record['model_id']} · {record['status']} · {record['provider_id']} "
                    f"· 任务 {record['task_id']} · 运行 {record['run_id']}"
                )
        if error is not None:
            self._error(error)

    def refresh_history(self) -> None:
        if self.workspace is None:
            return
        history = self.workspace.history
        model = self.history.model.currentData()
        task = self.history.task.text().strip()
        self._start(
            "查询运行历史",
            lambda _report, _cancel: history.list_runs(model=model, task=task or None),
            self.history.show_runs,
        )

    def history_action(self, action: str) -> None:
        workspace = self.workspace
        if workspace is None or self.worker is not None:
            return
        try:
            ids = self.history.selection()
        except ValueError as error:
            self._error(error)
            return

        if action == "inspect":
            self._start(
                "读取运行详情",
                lambda _report, _cancel: [workspace.history.details(run_id) for run_id in ids],
                self.history.show_details,
            )
        elif action == "open":
            self._start(
                "校验并打开历史结果",
                lambda _report, _cancel: GridResults(
                    tuple(workspace.history.open_result(run_id) for run_id in ids),
                    tuple(workspace.history.details(run_id) for run_id in ids),
                ),
                lambda results: self._simulation_done((results, None)),
            )
        else:
            disabled = self.preferences.disabled("models")
            allow_sync = self._database_sync_allowed()

            def rerun(
                report: Callable[[object], None], cancelled: Event
            ) -> tuple[GridResults, Exception | None]:
                requests, manual, parents = workspace.history.prepare_rerun(ids)
                if len({job.model for job in requests}) != len(requests):
                    raise ValueError("重跑的两个运行须属于不同模型")
                if any(job.model in disabled for job in requests):
                    raise ValueError("请先在模型管理中启用所选模型")
                jobs = [
                    replace(job, synchronize=job.synchronize and allow_sync) for job in requests
                ]
                return self._execute(workspace, jobs, manual, parents, report, cancelled)

            self._start("重新运行历史请求", rerun, self._simulation_done, cancellable=True)

    def _database_sync_allowed(self) -> bool:
        if "gfz" in self.preferences.disabled("sources"):
            self.log.appendPlainText("GFZ 历史下载已停用。Database 仍可读取已有观测。")
            return False
        return self.preferences.auto_sync

    def _source_enabled(self, source: str, enabled: bool) -> None:
        self.preferences.set_enabled("sources", source, enabled)

    def _prepare_set(self) -> None:
        if self.workspace is None or self.worker is not None:
            return
        moment = parse_utc(utc_text(self.inputs.time))
        self.sync_page.prepare_set(self.workspace.data.set_windows(moment))
        self.show_page(self.sync_page)

    def refresh_overview(self) -> None:
        workspace = self.workspace
        if workspace is not None:
            metadata = workspace.simulation.models.registry.metadata()
            self._start(
                "查询总览",
                lambda _report, _cancel: workspace.data.overview(workspace.history),
                lambda data: self.overview.show_overview(data, metadata),
            )

    def browse_observations(self) -> None:
        workspace = self.workspace
        if workspace is None or self.worker is not None:
            return
        try:
            window = self.browse_page.period.time_window()
        except ValueError as error:
            self._error(error)
            return
        filters = self.browse_page.filters()
        self._start(
            "查询本地空间环境记录",
            lambda _report, _cancel: workspace.data.browse(window, filters),
            self.browse_page.show_records,
        )

    def _choose_observation_export(self) -> None:
        if self.worker is not None or self.browse_page.result is None:
            return
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "导出环境数据",
            str(self.settings.data_root / "exports" / "observations.csv"),
            "CSV (*.csv)",
        )
        if filename:
            self.export_observations(Path(filename))

    def export_observations(self, path: Path) -> None:
        workspace, result = self.workspace, self.browse_page.result
        if workspace is not None and result is not None:
            self._start(
                "导出环境记录 CSV",
                lambda _report, _cancel: workspace.data.export_csv(path, result),
                lambda result_path: self.log.appendPlainText(f"导出位置 {result_path}"),
            )

    def refresh_downloads(self) -> None:
        workspace = self.workspace
        if workspace is not None:
            self._start(
                "查询下载任务",
                lambda _report, _cancel: workspace.data.jobs(),
                self.sync_page.show_jobs,
            )

    def sync_observations(self, mode: SyncMode) -> None:
        if self.workspace is None or self.worker is not None:
            return
        try:
            product = self.sync_page.selected_product()
            window = self.sync_page.period.time_window()
        except ValueError as error:
            self._error(error)
            return
        self._sync(product, window, mode)

    def retry_download(self) -> None:
        if self.workspace is None or self.worker is not None:
            return
        try:
            product, window = self.sync_page.retryable_job()
        except ValueError as error:
            self._error(error)
            return
        self._sync(product, window, SyncMode.MANUAL)

    def _sync(self, product: Product, window: TimeWindow, mode: SyncMode) -> None:
        workspace = self.workspace
        if workspace is None:
            return
        disabled = self.preferences.disabled("sources")

        def run(report: Callable[[object], None], cancelled: Event) -> tuple[Any, ...]:
            with operation_context(report, cancelled):
                try:
                    result = workspace.data.sync(product, window, mode, disabled)
                except SimulationCancelled as error:
                    return workspace.data.jobs(), None, error
            return workspace.data.jobs(), result, None

        def finish(outcome: tuple[Any, SyncResult | None, Exception | None]) -> None:
            jobs, result, error = outcome
            self.sync_page.show_jobs(jobs)
            if error is not None:
                self._error(error)
            if result is not None:
                self.sync_page.show_coverage(result)
                failures = [job.error for job in result.jobs if job.error]
                if failures:
                    self._error(ValueError(f"{len(failures)} 个下载任务失败 · {failures[0]}"))
                elif not result.after.complete:
                    self.status.setText("仍有缺口 · 见覆盖详情")

        self._start("空间环境同步", run, finish, cancellable=True)
