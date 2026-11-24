"""Qt presentation for fixed-location density time series."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtWidgets import QComboBox, QSizePolicy, QVBoxLayout, QWidget

from thermodensity.core.schemas import DensityField
from thermodensity.gui.widgets.inputs import display_json, label, text_box
from thermodensity.visualization.density_time_series import (
    TimeSeriesScale,
    draw_time_series,
)


@dataclass(frozen=True)
class TimeSeriesResults:
    fields: tuple[DensityField, ...]
    records: tuple[dict[str, Any], ...]


class TimeSeriesPane(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.results: TimeSeriesResults | None = None
        self._layout = QVBoxLayout(self)
        self.scale = QComboBox()
        self.scale.addItem("对数纵轴", "log")
        self.scale.addItem("线性纵轴", "linear")
        self.scale.currentIndexChanged.connect(self.render_chart)
        self._layout.addWidget(self.scale)
        self.diagnostics = label("设置定点和 UTC 时段后运行模拟")
        self._layout.addWidget(self.diagnostics)
        self.canvas = FigureCanvasQTAgg(Figure(layout="constrained"))  # type: ignore[no-untyped-call]
        self.canvas.setMinimumHeight(260)
        self.canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._layout.addWidget(self.canvas, 1)
        self.provenance = text_box()
        self.provenance.setMaximumHeight(145)
        self._layout.addWidget(self.provenance)

    def _use_figure(self, figure: Figure) -> None:
        old = self.canvas
        self.canvas = FigureCanvasQTAgg(figure)  # type: ignore[no-untyped-call]
        self.canvas.setMinimumHeight(260)
        self.canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._layout.replaceWidget(old, self.canvas)
        old.hide()
        old.deleteLater()
        self.canvas.show()
        self.canvas.draw_idle()  # type: ignore[no-untyped-call]

    def set_results(self, results: TimeSeriesResults | None) -> None:
        self.results = results
        self.render_chart()

    def render_chart(self) -> None:
        results = self.results
        if results is None or not results.fields:
            self.diagnostics.setText("设置定点和 UTC 时段后运行模拟")
            self.provenance.clear()
            self._use_figure(Figure(layout="constrained"))
            return
        figure = draw_time_series(
            results.fields, scale=cast(TimeSeriesScale, self.scale.currentData())
        )
        reference = results.fields[0]
        first_time = cast(datetime, reference.time_utc.flat[0])
        last_time = cast(datetime, reference.time_utc.flat[-1])
        lines = [
            f"{reference.time_utc.size:,} 个 UTC 采样点 · "
            f"{first_time.isoformat()} 至 {last_time.isoformat()} · kg/m³"
        ]
        for field in results.fields:
            values = np.asarray(field.density_kg_m3)
            name = field.calculation_metadata.get("model_name", field.model_id)
            lines.append(
                f"{name} · 最小 {values.min():.6g} · 最大 {values.max():.6g} "
                f"· 均值 {values.mean():.6g}"
            )
        self.diagnostics.setText("\n".join(lines))
        self.provenance.setPlainText(display_json(list(results.records)))
        self._use_figure(figure)
