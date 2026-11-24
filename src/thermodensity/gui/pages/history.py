"""Run and task history controls. All persisted rows arrive from the history service."""

from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from thermodensity.gui.widgets.inputs import display_json, label, rows_to_table, text_box
from thermodensity.models.base import ModelMetadata


class HistoryPage(QWidget):
    refresh = Signal()
    inspect = Signal()
    reopen = Signal()
    rerun = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.addWidget(label("按模型和任务筛选。选择同一任务的两个模型可恢复并列比较。"))
        bar = QHBoxLayout()
        self.model = QComboBox()
        self.task = QLineEdit()
        self.task.setPlaceholderText("任务 UUID（可选）")
        for widget in (self.model, self.task):
            bar.addWidget(widget)
        for title, signal in (
            ("刷新", self.refresh),
            ("运行详情", self.inspect),
            ("打开结果", self.reopen),
            ("按原设置重跑", self.rerun),
        ):
            button = QPushButton(title)
            button.clicked.connect(signal)
            bar.addWidget(button)
        layout.addLayout(bar)
        self.table = QTableWidget()
        self.table.setObjectName("historyRuns")
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.cellDoubleClicked.connect(lambda _r, _c: self.inspect.emit())
        self.details = text_box()
        split = QSplitter()
        split.addWidget(self.table)
        split.addWidget(self.details)
        split.setSizes([700, 500])
        layout.addWidget(split, 1)
        self.records: list[dict[str, Any]] = []

    def set_models(self, metadata: tuple[ModelMetadata, ...]) -> None:
        self.model.clear()
        self.model.addItem("全部模型", None)
        for model in metadata:
            self.model.addItem(model.model_name, model.model_id)

    def show_runs(self, records: list[dict[str, Any]]) -> None:
        self.records = records
        columns = (
            "model_name",
            "time_utc",
            "altitude_km",
            "driver_mode",
            "status",
            "task_id",
            "run_id",
        )
        rows_to_table(
            self.table,
            ("模型", "UTC 模拟时刻", "km", "驱动", "状态", "任务 ID", "运行 ID"),
            ([row[key] for key in columns] for row in records),
        )
        self.table.resizeColumnsToContents()

    def selection(self) -> tuple[str, ...]:
        indexes = sorted(index.row() for index in self.table.selectionModel().selectedRows())
        if not (1 <= len(indexes) <= 2):
            raise ValueError("请选择一至两个运行记录")
        selected = [self.records[i] for i in indexes]
        if len(selected) == 2 and (
            selected[0]["task_id"] is None or selected[0]["task_id"] != selected[1]["task_id"]
        ):
            raise ValueError("请选择同一任务下的两个模型或一条运行")
        selected.sort(
            key=lambda row: (
                row["started_at_utc"] is None,
                row["started_at_utc"] or row["run_id"],
                str(row["run_id"]),
            )
        )
        return tuple(str(row["run_id"]) for row in selected)

    def show_details(self, data: Any) -> None:
        self.details.setPlainText(display_json(data))
