"""UTC, coverage and space-weather views backed by the desktop data service."""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

import matplotlib.dates as mdates
import pandas as pd
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import QDateTime, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from thermodensity.data.coverage import CoverageState
from thermodensity.data.repositories.observations import DownloadStatus
from thermodensity.data.synchronization import SyncMode, SyncResult
from thermodensity.data.types import FIELDS, Product, TimeWindow, parse_utc
from thermodensity.gui.widgets.inputs import (
    display_json,
    label,
    rows_to_table,
    text_box,
    utc_edit,
    utc_text,
)
from thermodensity.models.base import ModelMetadata
from thermodensity.services.data_service import QueryFilters
from thermodensity.services.desktop_data import BrowseResult, Overview


class Period(QWidget):
    def __init__(self) -> None:
        super().__init__()
        end = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        self.start = utc_edit(end - timedelta(days=1))
        self.end = utc_edit(end)
        form = QFormLayout(self)
        form.addRow("开始 UTC（含）", self.start)
        form.addRow("结束 UTC（不含）", self.end)

    def set_window(self, window: TimeWindow) -> None:
        for edit, date in ((self.start, window.start), (self.end, window.end)):
            edit.setDateTime(QDateTime.fromString(date.isoformat(), Qt.DateFormat.ISODate))

    def time_window(self) -> TimeWindow:
        return TimeWindow(parse_utc(utc_text(self.start)), parse_utc(utc_text(self.end)))


def frame_rows(frame: pd.DataFrame, columns: tuple[str, ...]) -> Iterable[tuple[Any, ...]]:
    return frame.loc[:, list(columns)].itertuples(index=False, name=None)


class OverviewPage(QWidget):
    refresh = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        self.message = label("正在打开本地库")
        layout.addWidget(self.message)
        button = QPushButton("刷新总览")
        button.clicked.connect(self.refresh)
        layout.addWidget(button)
        self.table = QTableWidget()
        self.coverage = QTableWidget()
        tab = QTabWidget()
        tab.addTab(self.table, "本地记录")
        tab.addTab(self.coverage, "最近区间检查")
        layout.addWidget(tab, 2)
        self.models = text_box()
        self.models.setMaximumHeight(180)
        layout.addWidget(self.models, 1)
        self.recent = text_box()
        layout.addWidget(self.recent, 2)

    def show_overview(self, data: Overview, models: tuple[ModelMetadata, ...]) -> None:
        frame = data.stored
        present = set(frame["source"])
        summary = " · ".join(
            f"{name.upper()} {'有记录' if name in present else '为空'}"
            for name in ("omni", "gfz", "kyoto", "jb2008")
        )
        self.message.setText(
            f"DuckDB {data.size_bytes / 1024**2:.2f} MiB · {summary}\n"
            + (
                f"已存 UTC {frame.first_utc.min()} → {frame.last_utc.max()} · "
                f"最近更新 {frame.updated_utc.max()}\n"
                if not frame.empty
                else "当前库为空。可在数据同步页下载，或选择已有数据目录。\n"
            )
            + "起止时间表示已有记录范围。请用数据同步页检查指定区间是否连续完整。"
        )
        columns = (
            "source",
            "product_id",
            "cadence_seconds",
            "first_utc",
            "last_utc",
            "rows",
            "nonnull_rows",
            "updated_utc",
        )
        rows_to_table(
            self.table,
            ("来源", "产品", "秒", "最早 UTC", "最晚 UTC", "记录", "非空", "最近更新 UTC"),
            frame_rows(frame, columns),
        )
        check_columns = (
            "source",
            "product_id",
            "parameter",
            "start_utc",
            "end_utc",
            "complete",
            "missing_spans",
            "stale_spans",
            "checked_at_utc",
        )
        rows_to_table(
            self.coverage,
            (
                "来源",
                "产品",
                "参数",
                "开始 UTC",
                "结束 UTC",
                "无缺口",
                "缺口数",
                "待更新段",
                "检查时间 UTC",
            ),
            frame_rows(data.coverage, check_columns),
        )
        self.models.setPlainText(
            "\n".join(
                f"{model.model_name} · {model.status} · 验证 {model.validation_status}\n"
                f"许可 {model.license_status}"
                for model in models
            )
        )
        lines = ["最近运行、警告与错误"]
        for row in data.runs:
            lines.append(
                f"{row['started_at_utc']} · {row['model_name']} · {row['status']}"
                + (f" · {row['error_message']}" if row["error_message"] else "")
            )
            lines.extend(f"    警告：{warning}" for warning in row["warnings"])
        failures = data.downloads[data.downloads["status"] == "failed"].drop_duplicates("job_id")
        for failed in failures.itertuples():
            lines.append(
                f"{failed.finished_at_utc} · {failed.source}/{failed.product_id}"
                f" · {failed.error_message}"
            )
        self.recent.setPlainText("\n".join(lines))


class BrowsePage(QWidget):
    browse = Signal()
    export = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        split = QSplitter()
        filters = QWidget()
        inputs = QFormLayout(filters)
        self.period = Period()
        inputs.addRow(self.period)
        self.source = QComboBox()
        self.product = QComboBox()
        self.cadence = QComboBox()
        self.parameter = QListWidget()
        self.parameters: tuple[Product, ...] = ()
        self.parameter.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.parameter.setMinimumHeight(215)
        for key, field in sorted(FIELDS.items()):
            field_item = QListWidgetItem(f"{key} · {field.unit}")
            field_item.setData(Qt.ItemDataRole.UserRole, key)
            self.parameter.addItem(field_item)
        inputs.addRow("来源", self.source)
        inputs.addRow("产品", self.product)
        inputs.addRow("原始采样", self.cadence)
        inputs.addRow(label("参数可多选，空选查询全部"))
        inputs.addRow(self.parameter)
        self.query = QPushButton("查询本地记录")
        self.query.clicked.connect(self.browse)
        self.export_button = QPushButton("导出本次查询 CSV…")
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self.export)
        inputs.addRow(self.query)
        inputs.addRow(self.export_button)
        self.source.currentIndexChanged.connect(self._source_changed)

        content = QWidget()
        results = QVBoxLayout(content)
        self.message = label("请选择 UTC 区间并查询本地记录")
        results.addWidget(self.message)
        figure = Figure(layout="constrained")
        self.canvas = FigureCanvasQTAgg(figure)  # type: ignore[no-untyped-call]
        self.canvas.setMinimumHeight(290)
        results.addWidget(self.canvas, 2)
        self.table = QTableWidget()
        results.addWidget(self.table, 1)
        split.addWidget(filters)
        split.addWidget(content)
        split.setSizes([320, 850])
        split.setStretchFactor(1, 1)
        layout.addWidget(split)
        self.result: BrowseResult | None = None

    def set_products(self, products: tuple[Product, ...]) -> None:
        self.parameters = products
        self.source.blockSignals(True)
        self.source.clear()
        self.source.addItem("全部来源", None)
        for source in sorted({item.source for item in products}):
            self.source.addItem(source, source)
        self.source.blockSignals(False)
        self.cadence.clear()
        self.cadence.addItem("全部分辨率", None)
        for cadence in sorted({item.cadence_seconds for item in products}):
            self.cadence.addItem(f"{cadence:g} s", cadence)
        self._source_changed()
        self.result = None
        self.export_button.setEnabled(False)
        self.message.setText("请选择 UTC 区间并查询本地记录")
        self.table.setRowCount(0)
        self.canvas.figure.clear()
        self.canvas.draw_idle()  # type: ignore[no-untyped-call]

    def _source_changed(self) -> None:
        source = self.source.currentData()
        self.product.clear()
        self.product.addItem("全部产品", None)
        for product in self.parameters:
            if source in (None, product.source):
                self.product.addItem(product.product_id, product.product_id)

    def filters(self) -> QueryFilters:
        filters: QueryFilters = {}
        if source := self.source.currentData():
            filters["source"] = source
        if product := self.product.currentData():
            filters["product_id"] = product
        if cadence := self.cadence.currentData():
            filters["cadence_seconds"] = cadence
        if items := self.parameter.selectedItems():
            filters["parameters"] = [item.data(Qt.ItemDataRole.UserRole) for item in items]
        return filters

    def show_records(self, data: BrowseResult) -> None:
        self.result = data
        count = len(data.records)
        self.export_button.setEnabled(count > 0)
        fields = (
            "time_utc",
            "parameter",
            "value",
            "unit",
            "quality_flag",
            "processing_level",
            "source",
            "product_id",
            "cadence_seconds",
            "version_code",
            "source_url",
            "raw_path",
        )
        rows_to_table(
            self.table,
            (
                "UTC",
                "参数",
                "值",
                "单位",
                "质量",
                "处理级别",
                "来源",
                "产品",
                "秒",
                "版本",
                "来源 URL",
                "原始文件",
            ),
            frame_rows(data.records.head(1000).fillna(""), fields),
        )
        self.table.resizeColumnsToContents()
        self.message.setText(
            f"共 {count:,} 条 · 图中前 {data.plotted:,} 条，表格前 {min(1000, count):,} 条"
            " · CSV 可导出本次查询全部记录。缺测处断线。"
            if count
            else "该区间或筛选条件没有本地记录。可在数据同步页检查缺口。"
        )
        figure = self.canvas.figure
        figure.clear()
        groups = sorted({item.unit for item in data.series})
        axes = {}
        for index, unit in enumerate(groups, start=1):
            axis = figure.add_subplot(len(groups), 1, index)
            axis.set_ylabel(unit)
            axis.grid(alpha=0.25)
            locator = mdates.AutoDateLocator(tz=UTC)  # type: ignore[no-untyped-call]
            axis.xaxis.set_major_locator(locator)
            axis.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator, tz=UTC))  # type: ignore[no-untyped-call]
            axes[unit] = axis
        for series in data.series:
            axes[series.unit].plot(
                series.times, series.values, label=series.name, marker=".", markersize=2
            )
        for axis in axes.values():
            axis.legend(fontsize=7, loc="best")
        if axes:
            figure.supxlabel("UTC")
        self.canvas.draw_idle()  # type: ignore[no-untyped-call]


class SyncPage(QWidget):
    synchronize = Signal(object)
    retry_failed = Signal()
    refresh = Signal()
    source_setting = Signal(str, bool)
    global_setting = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.addWidget(
            label(
                "历史同步开关控制项目 DuckDB。模型原生 Automatic 使用自己的缓存与下载策略。"
                "SET 专用产品可显式写入项目库，供 JB2008 Database 使用。"
            )
        )
        bar = QHBoxLayout()
        self.product = QComboBox()
        self.source_enabled = QCheckBox("启用此来源的历史下载")
        self.auto_sync = QCheckBox("允许 Database 按需下载")
        for widget in (QLabel("产品"), self.product, self.source_enabled, self.auto_sync):
            bar.addWidget(widget)
        layout.addLayout(bar)
        self.detail = label("")
        layout.addWidget(self.detail)
        self.period = Period()
        layout.addWidget(self.period)
        actions = QHBoxLayout()
        self.backfill = QPushButton("补齐缺口")
        self.update_button = QPushButton("更新整个区间")
        for button, mode in (
            (QPushButton("检查本地覆盖"), SyncMode.OFFLINE),
            (self.backfill, SyncMode.ONLINE),
            (self.update_button, SyncMode.MANUAL),
        ):
            button.clicked.connect(lambda _checked=False, mode=mode: self.synchronize.emit(mode))
            actions.addWidget(button)
        self.retry = QPushButton("重试所选任务")
        self.retry.clicked.connect(self.retry_failed)
        actions.addWidget(self.retry)
        refresh = QPushButton("刷新任务记录")
        refresh.clicked.connect(self.refresh)
        actions.addWidget(refresh)
        layout.addLayout(actions)
        self.result = text_box()
        self.result.setMaximumHeight(155)
        layout.addWidget(self.result)
        self.canvas = FigureCanvasQTAgg(Figure(layout="constrained"))  # type: ignore[no-untyped-call]
        self.canvas.setMinimumHeight(140)
        self.canvas.setMaximumHeight(210)
        layout.addWidget(self.canvas, 1)
        self.jobs = QTableWidget()
        self.jobs.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.jobs.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.jobs_data = pd.DataFrame()
        self._all_jobs = pd.DataFrame()
        filters = QHBoxLayout()
        filters.addWidget(QLabel("任务状态"))
        self.job_status = QComboBox()
        self.job_status.addItem("全部", None)
        for state in DownloadStatus:
            self.job_status.addItem(state.value, state.value)
        self.job_status.currentIndexChanged.connect(self._render_jobs)
        filters.addWidget(self.job_status)
        filters.addStretch()
        layout.addLayout(filters)
        layout.addWidget(self.jobs, 1)
        self.job_details = text_box()
        self.job_details.setMaximumHeight(100)
        layout.addWidget(self.job_details)
        self.jobs.currentCellChanged.connect(self._inspect_job)
        self.products: tuple[Product, ...] = ()
        self.disabled: set[str] = set()
        self._set_windows: dict[Product, TimeWindow] = {}
        self.product.currentIndexChanged.connect(self._show_product)
        self.source_enabled.toggled.connect(self._source_changed)
        self.auto_sync.toggled.connect(self.global_setting)

    def set_products(self, products: tuple[Product, ...], disabled: set[str], auto: bool) -> None:
        self._set_windows.clear()
        self.products = products
        self.disabled = disabled
        self.product.blockSignals(True)
        self.product.clear()
        for item in products:
            self.product.addItem(f"{item.source} / {item.product_id}")
        self.product.blockSignals(False)
        self.auto_sync.blockSignals(True)
        self.auto_sync.setChecked(auto)
        self.auto_sync.blockSignals(False)
        self._show_product()
        self.result.clear()
        self.jobs_data = pd.DataFrame()
        self.jobs.setRowCount(0)
        self.job_details.clear()
        self.canvas.figure.clear()
        self.canvas.draw_idle()  # type: ignore[no-untyped-call]

    def selected_product(self) -> Product:
        index = self.product.currentIndex()
        if index < 0:
            raise ValueError("请选择数据产品")
        return self.products[index]

    def select_product(self, source: str, product_id: str) -> None:
        for i, product in enumerate(self.products):
            if (product.source, product.product_id) == (source, product_id):
                self.product.setCurrentIndex(i)
                return
        raise ValueError(f"找不到产品 {source}/{product_id}")

    def _source_changed(self, enabled: bool) -> None:
        source = self.selected_product().source
        if enabled:
            self.disabled.discard(source)
        else:
            self.disabled.add(source)
        self.source_setting.emit(source, enabled)

    def prepare_set(self, windows: dict[Product, TimeWindow]) -> None:
        self._set_windows = windows
        self.select_product("jb2008", "SOLFSMY.TXT")
        self._show_product()
        self.result.setPlainText(
            "分别选择 SOLFSMY.TXT 和 DTCFILE.TXT，点击补齐缺口。"
            "各产品的 UTC 区间按当前模拟时刻和模型驱动规则预填。"
        )

    def _show_product(self) -> None:
        item = self.selected_product()
        if window := self._set_windows.get(item):
            self.period.set_window(window)
        self.source_enabled.blockSignals(True)
        self.source_enabled.setChecked(item.source not in self.disabled)
        self.source_enabled.blockSignals(False)
        self.detail.setText(
            f"原始分辨率 {item.cadence_seconds} 秒 · 参数 {', '.join(item.parameters)}"
        )

    def show_jobs(self, jobs: pd.DataFrame) -> None:
        self._all_jobs = jobs
        self._render_jobs()

    def _render_jobs(self) -> None:
        jobs = self._all_jobs
        status = self.job_status.currentData()
        if status and not jobs.empty:
            jobs = jobs[jobs["status"] == status]
        self.jobs_data = jobs
        fields = (
            "source",
            "product_id",
            "requested_start_utc",
            "requested_end_utc",
            "status",
            "attempts",
            "row_count",
            "error_message",
            "relative_path",
        )
        rows_to_table(
            self.jobs,
            ("来源", "产品", "开始 UTC", "结束 UTC", "状态", "尝试", "记录", "错误", "原始文件"),
            frame_rows(jobs.fillna(""), fields),
        )
        self.jobs.resizeColumnsToContents()
        self.job_details.clear()

    def _inspect_job(self, row: int, _column: int, _old_row: int, _old_column: int) -> None:
        if 0 <= row < len(self.jobs_data):
            self.job_details.setPlainText(
                display_json(self.jobs_data.fillna("").iloc[row].to_dict())
            )

    def retryable_job(self) -> tuple[Product, TimeWindow]:
        index = self.jobs.currentRow()
        if index < 0 or not DownloadStatus(self.jobs_data.iloc[index]["status"]).retryable:
            raise ValueError("请先选择失败、取消或中断的下载记录")
        row = self.jobs_data.iloc[index]
        self.select_product(row["source"], row["product_id"])
        return self.selected_product(), TimeWindow(
            row["requested_start_utc"], row["requested_end_utc"]
        )

    def show_coverage(self, result: SyncResult) -> None:
        report = result.after
        lines = [
            f"{report.product.source}/{report.product.product_id} · "
            + (
                "指定采样点覆盖完整"
                if report.complete and report.spans
                else "含缺口"
                if report.spans
                else "区间内没有该分辨率的采样边界"
            )
        ]
        for job in result.jobs:
            lines.append(f"{job.job_id} · {job.error or f'写入 {job.rows:,} 条'}")
        for span in report.spans:
            lines.append(
                f"{span.parameter} · {span.state} · [{span.window.start}, {span.window.end})"
            )
        self.result.setPlainText("\n".join(lines))
        figure = self.canvas.figure
        figure.clear()
        axis = figure.add_subplot(111)
        colors = {
            CoverageState.AVAILABLE: "#258377",
            CoverageState.MISSING: "#c85851",
            CoverageState.STALE: "#bb842d",
        }
        for i, name in enumerate(report.parameters):
            for state, color in colors.items():
                ranges = [
                    (
                        mdates.date2num(span.window.start),  # type: ignore[no-untyped-call]
                        (span.window.end - span.window.start).total_seconds() / 86400,
                    )
                    for span in report.spans
                    if span.parameter == name and span.state == state
                ]
                if ranges:
                    axis.broken_barh(ranges, (i - 0.34, 0.68), facecolors=color)
        locator = mdates.AutoDateLocator(tz=UTC)  # type: ignore[no-untyped-call]
        axis.xaxis.set_major_locator(locator)
        axis.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator, tz=UTC))  # type: ignore[no-untyped-call]
        axis.set_xlim(mdates.date2num(report.window.start), mdates.date2num(report.window.end))  # type: ignore[no-untyped-call]
        axis.set_yticks(
            list(range(len(report.parameters))), labels=list(report.parameters), fontsize=7
        )
        axis.set_xlabel("UTC · green available / red missing / amber stale")
        self.canvas.draw_idle()  # type: ignore[no-untyped-call]
