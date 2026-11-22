"""Interactive density and comparison maps, owned by the Qt main thread."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast

import cartopy.crs as ccrs
import numpy as np
from cartopy.mpl.geoaxes import GeoAxes
from matplotlib.backend_bases import MouseEvent
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from thermodensity.compute.comparison import Difference, compare_fields, require_aligned
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.schemas import DensityField
from thermodensity.gui.widgets.inputs import display_json, label, rows_to_table, text_box
from thermodensity.visualization.density_map import (
    ColorLimits,
    Projection,
    Scale,
    draw_map,
    nearest_grid_point,
    validate_color_limits,
)


@dataclass(frozen=True)
class MapStyle:
    scale: Scale = "log10"
    projection: Projection = "plate_carree"
    limits: ColorLimits | None = None


@dataclass(frozen=True)
class GridResults:
    fields: tuple[DensityField, ...]
    records: tuple[dict[str, Any], ...]

    def request(self, index: int) -> GridRequest:
        field = self.fields[index]
        return GridRequest(
            field.model_id,
            cast(datetime, field.time_utc.flat[0]),
            float(field.altitude_km.flat[0]),
            GlobalGrid(int(self.records[index]["grid_resolution_deg"])),
        )


class MapOptions(QWidget):
    applied = Signal()

    def __init__(self) -> None:
        super().__init__()
        bar = QHBoxLayout(self)
        bar.setContentsMargins(0, 0, 0, 0)
        self.scale = QComboBox()
        self.scale.addItem("log₁₀ 密度", "log10")
        self.scale.addItem("线性密度", "linear")
        self.projection = QComboBox()
        self.projection.addItem("Plate Carrée", "plate_carree")
        self.projection.addItem("Robinson", "robinson")
        self.manual = QCheckBox("手动色标")
        self.minimum = QLineEdit()
        self.minimum.setPlaceholderText("下限")
        self.maximum = QLineEdit()
        self.maximum.setPlaceholderText("上限")
        self.minimum.setEnabled(False)
        self.maximum.setEnabled(False)
        self.manual.toggled.connect(self.minimum.setEnabled)
        self.manual.toggled.connect(self.maximum.setEnabled)
        apply = QPushButton("应用地图设置")
        apply.clicked.connect(self.applied)
        for control in (
            self.scale,
            self.projection,
            self.manual,
            self.minimum,
            self.maximum,
            apply,
        ):
            bar.addWidget(control)

    def selected_style(self) -> MapStyle:
        limits = None
        if self.manual.isChecked():
            try:
                limits = validate_color_limits(
                    (float(self.minimum.text()), float(self.maximum.text()))
                )
            except ValueError as error:
                raise ValueError("请输入手动色标的有限上下限，下限须小于上限") from error
        return MapStyle(self.scale.currentData(), self.projection.currentData(), limits)


class MapPane(QWidget):
    def __init__(self, *, comparison: bool = False) -> None:
        super().__init__()
        self.comparison = comparison
        self.results: GridResults | None = None
        self.map_style = MapStyle()
        self._shown: tuple[DensityField, ...] = ()
        self._difference: Difference | None = None
        self._dirty = True
        self._last_coordinate: tuple[float, float] | None = None
        self._differences: tuple[Difference, ...] = ()
        self._layout = QVBoxLayout(self)
        self.mode = QComboBox()
        self.mode.setObjectName("comparisonView" if comparison else "densityModel")
        self._layout.addWidget(self.mode)
        self.mode.currentIndexChanged.connect(self.invalidate)
        self.diagnostics = label("运行全球模拟或从历史打开结果")
        self._layout.addWidget(self.diagnostics)
        figure = Figure(layout="constrained")
        self.canvas = FigureCanvasQTAgg(figure)  # type: ignore[no-untyped-call]
        self.canvas.setMinimumHeight(260)
        self.canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._layout.addWidget(self.canvas, 1)
        self.canvas.mpl_connect("button_press_event", self._pick)
        point_bar = QHBoxLayout()
        self.latitude = QDoubleSpinBox()
        self.latitude.setRange(-90, 90)
        self.latitude.setDecimals(4)
        self.longitude = QDoubleSpinBox()
        self.longitude.setRange(-180, 180)
        self.longitude.setDecimals(4)
        query = QPushButton("查询最近网格点")
        query.clicked.connect(self.query_point)
        for widget in (QLabel("纬度"), self.latitude, QLabel("经度"), self.longitude, query):
            point_bar.addWidget(widget)
        self._layout.addLayout(point_bar)
        self.point = label("点击地图或输入坐标查值")
        self.point.setObjectName("samplePoint")
        self._layout.addWidget(self.point)
        self.point_table = QTableWidget()
        self.point_table.setMaximumHeight(105)
        self.point_table.hide()
        self._layout.addWidget(self.point_table)
        self.provenance = text_box()
        self.provenance.setMaximumHeight(150)
        self.provenance.hide()
        details = QCheckBox("查看模型实际驱动、来源与质量")
        details.toggled.connect(self.provenance.setVisible)
        self._layout.addWidget(details)
        self._layout.addWidget(self.provenance)

    def _use_figure(self, figure: Figure) -> None:
        old = self.canvas
        self.canvas = FigureCanvasQTAgg(figure)  # type: ignore[no-untyped-call]
        self.canvas.setMinimumHeight(260)
        self.canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.canvas.mpl_connect("button_press_event", self._pick)
        self._layout.replaceWidget(old, self.canvas)
        old.hide()
        old.deleteLater()
        self.canvas.show()
        self.canvas.draw_idle()  # type: ignore[no-untyped-call]

    def set_results(self, results: GridResults | None) -> None:
        self.results = results
        self._differences = ()
        self._last_coordinate = None
        self.point.setText("点击地图或输入坐标查值")
        self.point_table.hide()
        self.provenance.setPlainText(
            display_json(
                [
                    {
                        key: record.get(key)
                        for key in (
                            "model_name",
                            "driver_mode",
                            "provider_id",
                            "status",
                            "cached_from_run_id",
                            "calculation_metadata",
                            "inputs",
                        )
                    }
                    for record in results.records
                ]
            )
            if results
            else ""
        )
        self.mode.blockSignals(True)
        self.mode.clear()
        if results:
            fields = results.fields
            if self.comparison and len(fields) == 2:
                try:
                    self._differences = compare_fields(*fields)
                except ValueError as error:
                    self.diagnostics.setText(str(error))
                else:
                    self.mode.addItem("并列地图 · 统一色标")
                    self.mode.addItems(
                        [f"{item.formula} [{item.unit}]" for item in self._differences]
                    )
            elif not self.comparison:
                if len(fields) == 2:
                    try:
                        require_aligned(*fields)
                    except ValueError:
                        pass  # Each result can still be viewed on its own grid.
                    else:
                        self.mode.addItem("并列地图 · 统一色标", -1)
                for index, field in enumerate(fields):
                    name = str(field.calculation_metadata.get("model_name", field.model_id))
                    self.mode.addItem(name, index)
        self.mode.blockSignals(False)
        self.invalidate()

    def set_style(self, style: MapStyle) -> None:
        self.map_style = style
        self.invalidate()

    def invalidate(self) -> None:
        self._dirty = True
        if self.isVisible():
            self.render_map()

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        self.render_map()

    def render_map(self) -> None:
        if not self._dirty:
            return
        self._dirty = False
        index = self.mode.currentIndex()
        if self.results is None or index < 0:
            self._shown = ()
            self.diagnostics.setText(
                "比较需要同一网格、时刻和高度下的两份结果"
                if self.comparison
                else "运行全球模拟或从历史打开结果"
            )
            self._use_figure(Figure(layout="constrained"))
            return
        selected = self._selected_field()
        request = self.results.request(max(0, selected))
        self._shown = self.results.fields if selected < 0 else (self.results.fields[selected],)
        difference = self._differences[index - 1] if self.comparison and index > 0 else None
        self._difference = difference
        figure, warnings = draw_map(
            request,
            self._shown,
            scale=self.map_style.scale,
            projection=self.map_style.projection,
            difference=difference,
            color_limits=self.map_style.limits,
        )
        lines = []
        if self.comparison:
            name_a, name_b = (
                field.calculation_metadata.get("model_name", field.model_id)
                for field in self._shown
            )
            lines.append(f"A = {name_a}，B = {name_b}")
            if difference is not None:
                lines.append(
                    f"{difference.formula} · {difference.unit} · 屏蔽 {difference.masked_count} 点"
                )
        else:
            lines.append(
                f"{request.grid.shape[0]}×{request.grid.shape[1]}"
                f" · 每个模型 {request.grid.size:,} 点 · kg/m³"
            )
            for field in self._shown:
                values = field.density_kg_m3
                name = field.calculation_metadata.get("model_name", field.model_id)
                lines.append(
                    f"{name} · 最小 {np.min(values):.6g} · 最大 {np.max(values):.6g}"
                    f" · 均值（按网格点） {np.mean(values):.6g} · 中位数 {np.median(values):.6g}"
                )
        if warnings:
            lines.append("本地海岸线不可用，使用离线经纬网")
        self.diagnostics.setText("\n".join(lines))
        self._use_figure(figure)
        if self._last_coordinate is not None:
            self._show_sample(*self._last_coordinate)

    def _selected_field(self) -> int:
        return -1 if self.comparison else cast(int, self.mode.currentData())

    def _pick(self, event: MouseEvent) -> None:
        if not isinstance(event.inaxes, GeoAxes) or event.xdata is None or event.ydata is None:
            return
        axis = cast(GeoAxes, event.inaxes)
        if not axis.patch.contains_point((event.x, event.y)):
            return
        lon, lat = ccrs.PlateCarree().transform_point(event.xdata, event.ydata, axis.projection)
        if not np.isfinite([lon, lat]).all() or abs(lat) > 90.000001 or abs(lon) > 180.000001:
            return
        latitude, longitude = float(np.clip(lat, -90, 90)), float(np.clip(lon, -180, 180))
        self.latitude.setValue(latitude)
        self.longitude.setValue(longitude)
        self._show_sample(latitude, longitude)

    def query_point(self) -> None:
        self._show_sample(self.latitude.value(), self.longitude.value())

    def _show_sample(self, latitude: float, longitude: float) -> None:
        if self.results is None or not self._shown:
            return
        request = self.results.request(max(0, self._selected_field()))
        index = nearest_grid_point(request.grid, latitude, longitude)
        if index is None:
            return
        self._last_coordinate = latitude, longitude
        row, col = index
        self.point.setText(
            f"采样纬度 {request.grid.latitude[row]:g}°，经度 {request.grid.longitude[col]:g}°"
            f" · 行 {row}，列 {col}（从 0 开始） · {request.time_utc.isoformat()}"
            f" · {request.altitude_km:g} km"
        )
        rows = []
        for field in self._shown:
            record = next(
                item for item in self.results.records if str(item["run_id"]) == field.run_id
            )
            sources = sorted({trace.data_source for trace in field.driver_metadata})
            rows.append(
                (
                    field.calculation_metadata.get("model_name", field.model_id),
                    f"{np.asarray(field.density_kg_m3)[index]:.12e}",
                    f"{record['driver_mode']} / {record['provider_id']} / {', '.join(sources)}",
                )
            )
        rows_to_table(self.point_table, ("模型", "密度 kg/m³", "驱动来源"), rows)
        self.point_table.resizeColumnsToContents()
        self.point_table.show()
