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
from thermodensity.gui.pages.history import HistoryPage
from thermodensity.gui.pages.models import ModelsPage
from thermodensity.gui.pages.simulation import SimulationInputs, prepare_manual
from thermodensity.gui.preferences import DesktopPreferences
from thermodensity.gui.widgets.inputs import label, text_box
from thermodensity.gui.widgets.maps import GridResults, MapOptions, MapPane, MapStyle
from thermodensity.services.desktop_workspace import DesktopWorkspace
from thermodensity.services.simulation_service import ManualDriversByModel
from thermodensity.workers.compute_worker import Progress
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
        self._completion: Callable[[Any], None] | None = None
        self._closing = False
        self._cancelling = False
        self._last_progress = ""
        self._task_label = ""
        self.results: GridResults | None = None
        self.map_style = MapStyle()
        self.setWindowTitle(APP_NAME)
        self.resize(1370, 900)

        panel = QWidget(self)
        outer = QVBoxLayout(panel)
        top = QHBoxLayout()
        self.root_label = label(str(settings.data_root))
        self.log_label = label(str(settings.log_dir))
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
        self.stack = QStackedWidget()
        main.addWidget(self.navigation)
        main.addWidget(self.stack, 1)
        outer.addLayout(main, 1)

        self.inputs = SimulationInputs()
        self.inputs.start_requested.connect(self.start_simulation)
        self.inputs.preview.clicked.connect(self.preview_manual)
        scroller = QScrollArea()
        scroller.setWidgetResizable(True)
        scroller.setMinimumWidth(300)
        scroller.setWidget(self.inputs)
        self.map_options = MapOptions()
        self.map_options.applied.connect(self._apply_map_style)
        self.map = MapPane()
        self.export_button = QPushButton("导出当前结果…")
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self._choose_export)
        result_side = QWidget()
        result_layout = QVBoxLayout(result_side)
        result_layout.addWidget(self.map_options)
        result_layout.addWidget(self.map, 1)
        result_layout.addWidget(self.export_button)
        simulation = QSplitter()
        simulation.addWidget(scroller)
        simulation.addWidget(result_side)
        simulation.setStretchFactor(1, 1)
        simulation.setSizes([340, 860])
        self.comparison = MapPane(comparison=True)
        self.history = HistoryPage()
        self.history.refresh.connect(self.refresh_history)
        self.history.inspect.connect(lambda: self.history_action("inspect"))
        self.history.reopen.connect(lambda: self.history_action("open"))
        self.history.rerun.connect(lambda: self.history_action("rerun"))
        self.models = ModelsPage()
        self.models.changed.connect(self._model_enabled)

        self._add_page("全球密度模拟", simulation)
        self._add_page("多模型比较", self.comparison)
        self._add_page("模型管理", self.models)
        self._add_page("运行历史", self.history)
        self.navigation.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.navigation.currentRowChanged.connect(self._page_changed)
        self.navigation.setCurrentRow(0)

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
        self.statusBar().addPermanentWidget(self.log_label)
        self.setCentralWidget(panel)
        self._open_workspace(settings)

    def _add_page(self, title: str, widget: QWidget) -> None:
        self.navigation.addItem(title)
        self.stack.addWidget(widget)

    def _page_changed(self, index: int) -> None:
        if self.stack.widget(index) is self.history and self.worker is None:
            self.refresh_history()

    def _open_workspace(self, settings: AppSettings) -> None:
        self._start(
            "打开工作区",
            lambda _report, _cancel: DesktopWorkspace.open(settings),
            self._workspace_ready,
        )

    def _workspace_ready(self, workspace: DesktopWorkspace) -> None:
        logger.info("Desktop window opened (%s)", __version__)
        self.workspace = workspace
        self.settings = workspace.settings
        self.root_label.setText(str(self.settings.data_root))
        self.log_label.setText(str(self.settings.log_dir))
        if not self.preferences.root_pinned:
            self.preferences.set_data_root(self.settings.data_root)
        self.history.show_runs([])
        self.history.details.clear()
        self._show_results(None)
        metadata = workspace.simulation.models.registry.metadata()
        disabled = self.preferences.disabled("models")
        self.models.set_models(metadata, disabled)
        self.inputs.reset_models(metadata, disabled)
        self.history.set_models(metadata)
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
        self.models.setEnabled(False)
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
            self.worker.request_cancel()

    @Slot()
    def _finished(self) -> None:
        worker = self.worker
        if worker is None or self.sender() is not worker:
            return
        complete, self._completion = self._completion, None
        self.worker = None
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
        self.models.setEnabled(ready)
        self.map_options.setEnabled(True)
        self.export_button.setEnabled(self.results is not None)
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
        self.log.appendPlainText(info)
        if len(info) > 200:
            self.log.appendPlainText("可在日志中滚动查看完整详情")
        logger.info("%s", info)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.worker is None:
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
        self.export_button.setEnabled(results is not None and self.worker is None)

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
                lambda _report, _cancel: workspace.export.export(
                    results.fields,
                    directory,
                    scale=style.scale,
                    projection=style.projection,
                    color_limits=style.limits,
                ),
                lambda path: self.log.appendPlainText(f"导出位置 {path}"),
            )

    def preview_manual(self) -> None:
        workspace = self.workspace
        if workspace is None or self.worker is not None:
            return
        try:
            requests = self.inputs.requests(False, manual_only=True)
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
        try:
            requests = self.inputs.requests(self.preferences.auto_sync)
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
            allow_sync = self.preferences.auto_sync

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
