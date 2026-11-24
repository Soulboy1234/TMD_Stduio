"""Input controls for registry-backed desktop grid simulations."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from thermodensity.core.exceptions import ThermoDensityError
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.schemas import DriverMode, QualityPolicy
from thermodensity.core.time_series import PointTimeSeriesRequest
from thermodensity.gui.widgets.inputs import display_json, label, utc_edit, utc_text
from thermodensity.models.base import ModelMetadata, ModelStatus
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.services.manual_drivers import load_manual_drivers
from thermodensity.services.model_service import ModelService

MODE_NAMES = {
    DriverMode.AUTOMATIC: "Automatic · 原生或官方",
    DriverMode.DATABASE: "Database · 本地历史库",
    DriverMode.MANUAL: "Manual · 驱动文件",
}
RUNNABLE = {ModelStatus.AVAILABLE, ModelStatus.EXPERIMENTAL}


@dataclass
class ModelInput:
    selected: QCheckBox
    mode: QComboBox
    options: dict[str, QComboBox]


class SimulationInputs(QWidget):
    start_requested = Signal()
    prepare_set_requested = Signal()
    output_changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.form = QFormLayout(self)
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        # MSIS needs 40 days after the selected day for its centered F10.7 mean.
        historical = datetime.now(UTC) - timedelta(days=42)
        historical = historical.replace(hour=12, minute=0, second=0, microsecond=0)
        self.output = QComboBox()
        self.output.addItem("全球经纬度图", "global_grid")
        self.output.addItem("定点密度时间序列", "time_series")
        self.output.currentIndexChanged.connect(self._output_visibility)
        self.output.currentIndexChanged.connect(self.output_changed)
        self.form.addRow("模拟输出", self.output)
        self.time = utc_edit(historical.replace(hour=12, minute=0, second=0, microsecond=0))
        self.time.setToolTip(
            "默认选择 42 天前的 12:00 UTC，为 F10.7 的 81 天中心均值留出观测窗口。"
        )
        self.altitude = QDoubleSpinBox()
        self.altitude.setRange(0, 10000)
        self.altitude.setValue(400)
        self.altitude.setDecimals(3)
        self.resolution = QComboBox()
        for degrees in (5, 2, 1):
            self.resolution.addItem(f"{degrees}°", degrees)
        self.resolution.setCurrentIndex(1)
        self.time_label = QLabel("模拟时刻 (UTC)")
        self.form.addRow(self.time_label, self.time)
        self.form.addRow("几何高度 (km)", self.altitude)
        self.form.addRow("全球网格", self.resolution)
        self.series_end = utc_edit(historical + timedelta(hours=24))
        self.series_step = QSpinBox()
        self.series_step.setRange(1, 24 * 365)
        self.series_step.setValue(1)
        self.series_step.setSuffix(" h")
        self.latitude = QDoubleSpinBox()
        self.latitude.setRange(-90, 90)
        self.latitude.setDecimals(4)
        self.longitude = QDoubleSpinBox()
        self.longitude.setRange(-180, 180)
        self.longitude.setDecimals(4)
        self.form.addRow("结束时刻 (UTC)", self.series_end)
        self.form.addRow("时间步长", self.series_step)
        self.form.addRow("地理纬度 (°)", self.latitude)
        self.form.addRow("地理经度 (°)", self.longitude)
        self.models = QGroupBox("模型与驱动模式")
        self.model_layout = QVBoxLayout(self.models)
        self.form.addRow(self.models)
        self.sync = QCheckBox("允许 Database 自动补齐")
        self.sync.setChecked(True)
        self.form.addRow(self.sync)
        sync_hint = label("仅本地只限制 Database。Automatic 仍可使用模型提供方网络。")
        sync_hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.form.addRow(sync_hint)
        self.allow_provisional = QCheckBox("接受临时数据")
        self.allow_provisional.setChecked(True)
        self.allow_unknown = QCheckBox("接受未发布质量或预测状态的来源")
        self.allow_unknown.setChecked(True)
        self.allow_interpolation = QCheckBox("接受标为插值的驱动")
        self.allow_predicted = QCheckBox("接受预报驱动")
        self.quality_options = QWidget()
        quality_layout = QVBoxLayout(self.quality_options)
        quality_layout.setContentsMargins(4, 0, 4, 4)
        for policy in (
            self.allow_provisional,
            self.allow_unknown,
            self.allow_interpolation,
            self.allow_predicted,
        ):
            quality_layout.addWidget(policy)
        quality = QCheckBox("显示数据质量策略")
        quality.toggled.connect(self.quality_options.setVisible)
        self.form.addRow(quality)
        self.form.addRow(self.quality_options)
        self.quality_options.hide()
        self.manual_path: Path | None = None
        self.manual_button = QPushButton("导入 Manual JSON…")
        self.manual_button.clicked.connect(self._choose_manual)
        self.form.addRow(self.manual_button)
        self.manual_label = label("未选择驱动文件")
        self.form.addRow(self.manual_label)
        self.preview = QPushButton("预览并校验 Manual 驱动")
        self.form.addRow(self.preview)
        self.start = QPushButton("开始计算")
        self.start.setObjectName("startSimulation")
        self.start.clicked.connect(self.start_requested)
        self.set_link = QPushButton("准备 JB2008 的 SET 历史数据")
        self.set_link.clicked.connect(self.prepare_set_requested)
        self.form.addRow(self.set_link)
        self.entries: dict[str, ModelInput] = {}
        self.metadata: dict[str, ModelMetadata] = {}
        self._output_visibility()
        self._mode_visibility()

    @property
    def is_time_series(self) -> bool:
        return bool(self.output.currentData() == "time_series")

    def _output_visibility(self) -> None:
        series = self.is_time_series
        self.time_label.setText("开始时刻 (UTC)" if series else "模拟时刻 (UTC)")
        self.form.setRowVisible(self.resolution, not series)
        for widget in (self.series_end, self.series_step, self.latitude, self.longitude):
            self.form.setRowVisible(widget, series)
        self.start.setText("计算时间序列" if series else "开始计算")

    def reset_models(self, metadata: tuple[ModelMetadata, ...], disabled: set[str]) -> None:
        prior = {
            key: (
                item.selected.isChecked(),
                item.mode.currentData(),
                {option: combo.currentText() for option, combo in item.options.items()},
            )
            for key, item in self.entries.items()
        }
        while self.model_layout.count():
            item = self.model_layout.takeAt(0)
            if item is not None and (widget := item.widget()):
                widget.setParent(None)
                widget.deleteLater()
        self.entries.clear()
        self.metadata = {item.model_id: item for item in metadata}
        for model in metadata:
            if model.status not in RUNNABLE or model.model_id in disabled:
                continue
            box = QWidget()
            layout = QFormLayout(box)
            layout.setContentsMargins(4, 6, 4, 6)
            layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            prior_selection, prior_mode, prior_options = prior.get(
                model.model_id, (not self.entries, None, {})
            )
            selected = QCheckBox(model.model_name)
            selected.setToolTip(f"版本 {model.model_version}")
            selected.toggled.connect(self._mode_visibility)
            selected.setObjectName(f"model-{model.model_id}")
            selected.setChecked(prior_selection)
            bounds = model.valid_altitude_range
            layout.addRow(selected)
            if bounds:
                layout.addRow(QLabel(f"{bounds[0]:g}–{bounds[1]:g} km · {model.status}"))
            mode = QComboBox()
            mode.setObjectName(f"mode-{model.model_id}")
            for choice, title in MODE_NAMES.items():
                if choice in model.supported_driver_modes:
                    mode.addItem(title, choice.value)
            if (index := mode.findData(prior_mode)) >= 0:
                mode.setCurrentIndex(index)
            layout.addRow("驱动", mode)
            mode.currentIndexChanged.connect(self._mode_visibility)
            options = {}
            for name, choices in model.model_options.items():
                combo = QComboBox()
                combo.addItem("模型默认", "")
                combo.addItems(choices)
                combo.setCurrentText(prior_options.get(name, "模型默认"))
                layout.addRow("地磁活动" if name == "geomagnetic_activity" else name, combo)
                options[name] = combo
            self.model_layout.addWidget(box)
            self.entries[model.model_id] = ModelInput(selected, mode, options)
        if not self.entries:
            self.model_layout.addWidget(label("在模型管理中启用一个可运行模型"))
        self._mode_visibility()

    def _mode_visibility(self) -> None:
        manual = any(
            row.selected.isChecked() and row.mode.currentData() == DriverMode.MANUAL
            for row in self.entries.values()
        )
        for widget in (self.manual_button, self.manual_label, self.preview):
            widget.setVisible(manual)

    def _choose_manual(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择模型驱动 JSON", "", "JSON (*.json)")
        if path:
            self.manual_path = Path(path)
            self.manual_label.setText(path)
            self.preview.click()

    def requests(self, auto_sync: bool, *, manual_only: bool = False) -> list[GridRequest]:
        requests = []
        for key, entry in self.entries.items():
            mode = DriverMode(entry.mode.currentData())
            if not entry.selected.isChecked() or (manual_only and mode != DriverMode.MANUAL):
                continue
            meta = self.metadata[key]
            altitude = self.altitude.value()
            bounds = meta.valid_altitude_range
            if bounds and not bounds[0] <= altitude <= bounds[1]:
                raise ValueError(
                    f"{meta.model_name} 高度为 {altitude:g} km，"
                    f"允许范围 {bounds[0]:g}–{bounds[1]:g} km"
                )
            requests.append(
                GridRequest(
                    key,
                    utc_text(self.time),
                    altitude,
                    GlobalGrid(cast(int, self.resolution.currentData())),
                    driver_mode=mode,
                    quality_policy=QualityPolicy(
                        allow_provisional=self.allow_provisional.isChecked(),
                        allow_unknown=self.allow_unknown.isChecked(),
                        allow_interpolated=self.allow_interpolation.isChecked(),
                        allow_predicted=self.allow_predicted.isChecked(),
                    ),
                    synchronize=mode == DriverMode.DATABASE and auto_sync and self.sync.isChecked(),
                    model_options={
                        name: combo.currentText()
                        for name, combo in entry.options.items()
                        if combo.currentIndex() > 0
                    },
                )
            )
        if not (1 <= len(requests) <= 2):
            raise ValueError("请选择使用 Manual 的模型" if manual_only else "请选择一至两个模型")
        return requests

    def series_requests(
        self, auto_sync: bool, *, manual_only: bool = False
    ) -> list[PointTimeSeriesRequest]:
        requests = []
        for key, entry, mode, _meta, altitude in self._selected(manual_only):
            requests.append(
                PointTimeSeriesRequest(
                    key,
                    utc_text(self.time),
                    utc_text(self.series_end),
                    timedelta(hours=self.series_step.value()),
                    altitude,
                    self.latitude.value(),
                    self.longitude.value(),
                    driver_mode=mode,
                    quality_policy=self._quality_policy(),
                    synchronize=mode == DriverMode.DATABASE and auto_sync and self.sync.isChecked(),
                    model_options=self._model_options(entry),
                )
            )
        if not (1 <= len(requests) <= 2):
            raise ValueError("请选择使用 Manual 的模型" if manual_only else "请选择一至两个模型")
        return requests

    def _selected(
        self, manual_only: bool
    ) -> Iterator[tuple[str, ModelInput, DriverMode, ModelMetadata, float]]:
        for key, entry in self.entries.items():
            mode = DriverMode(entry.mode.currentData())
            if not entry.selected.isChecked() or (manual_only and mode != DriverMode.MANUAL):
                continue
            meta = self.metadata[key]
            altitude = self.altitude.value()
            bounds = meta.valid_altitude_range
            if bounds and not bounds[0] <= altitude <= bounds[1]:
                raise ValueError(
                    f"{meta.model_name} 高度为 {altitude:g} km，"
                    f"允许范围 {bounds[0]:g}–{bounds[1]:g} km"
                )
            yield key, entry, mode, meta, altitude

    def _quality_policy(self) -> QualityPolicy:
        return QualityPolicy(
            allow_provisional=self.allow_provisional.isChecked(),
            allow_unknown=self.allow_unknown.isChecked(),
            allow_interpolated=self.allow_interpolation.isChecked(),
            allow_predicted=self.allow_predicted.isChecked(),
        )

    @staticmethod
    def _model_options(entry: ModelInput) -> dict[str, str]:
        return {
            name: combo.currentText()
            for name, combo in entry.options.items()
            if combo.currentIndex() > 0
        }


def prepare_manual(
    models: ModelService,
    requests: list[GridRequest] | list[PointTimeSeriesRequest],
    path: Path | None,
) -> tuple[dict[str, dict[str, ManualValue]], str]:
    selected = [r for r in requests if r.driver_mode == DriverMode.MANUAL]
    if not selected:
        return {}, ""
    if path is None:
        raise ValueError("Manual 模式需要导入驱动 JSON")
    contents = load_manual_drivers(path)
    drivers = {request.model: contents.get(request.model, {}) for request in selected}
    preview = {}
    errors = []
    for request in selected:
        items = drivers[request.model]
        preview[request.model] = {
            name: {
                "值": value.values,
                "单位": value.unit,
                "UTC 标签": value.time_tags,
                "文件 SHA-256": value.source.file_hash,
            }
            for name, value in items.items()
        }
        try:
            sampling = (
                request.sampling_request()
                if isinstance(request, PointTimeSeriesRequest)
                else request.point_request()
            )
            models.prepare(sampling, items)
        except (ThermoDensityError, ValueError, TypeError) as error:
            errors.append(f"{request.model}: {error}")
    if errors:
        raise ValueError("\n".join(errors) + "\n\n" + display_json(preview))
    return drivers, display_json(preview)
