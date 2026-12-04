"""Render console figures as inline PNG data URLs using the Agg backend."""

import base64
import math
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from io import BytesIO
from typing import Any, cast

import matplotlib.dates as mdates
import numpy as np
from cartopy.mpl.geoaxes import GeoAxes
from matplotlib import colormaps, font_manager
from matplotlib import ticker as mticker
from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from thermodensity.compute.comparison import Difference, compare_fields
from thermodensity.core.grid import GridRequest
from thermodensity.core.schemas import DensityField
from thermodensity.data.types import TimeWindow
from thermodensity.services.desktop_data import BrowseResult, Series
from thermodensity.visualization.density_map import (
    MAP_COLORMAP,
    ColorLimits,
    Projection,
    Scale,
    draw_map,
)
from thermodensity.visualization.density_section import (
    SectionAxis,
    SectionScale,
    draw_section,
)
from thermodensity.visualization.density_time_series import TimeSeriesScale, draw_time_series
from thermodensity.visualization.globe import render_texture

PNG_DPI = 110
DIFFERENCE_KEYS = ("absolute", "relative", "log10")
DIFFERENCE_LABELS = {
    "absolute": "绝对差 A − B [kg m-3]",
    "relative": "相对差 100 × (A − B) / B [%]",
    "log10": "对数比 log10(A / B)",
}


def png_data_url(figure: Figure) -> tuple[str, int, int]:
    buffer = BytesIO()
    figure.savefig(buffer, format="png", dpi=PNG_DPI)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    width = round(figure.get_figwidth() * PNG_DPI)
    height = round(figure.get_figheight() * PNG_DPI)
    return f"data:image/png;base64,{encoded}", width, height


def _map_axes(figure: Figure) -> list[dict[str, Any]]:
    FigureCanvasAgg(figure)
    figure.canvas.draw()
    boxes = []
    for axis in figure.axes:
        if not isinstance(axis, GeoAxes):
            continue
        box = axis.get_window_extent()
        boxes.append(
            {
                "title": axis.get_title(),
                "bbox": [
                    round(box.x0, 2),
                    round(box.y0, 2),
                    round(box.width, 2),
                    round(box.height, 2),
                ],
            }
        )
    return boxes


def _stats(field: DensityField) -> str:
    values = np.asarray(field.density_kg_m3)
    name = field.calculation_metadata.get("model_name", field.model_id)
    return (
        f"{name} · 最小 {np.min(values):.6g} · 最大 {np.max(values):.6g}"
        f" · 均值（按网格点） {np.mean(values):.6g} · 中位数 {np.median(values):.6g}"
    )


def map_view(
    request: GridRequest,
    fields: Sequence[DensityField],
    *,
    view: str,
    scale: Scale,
    projection: Projection,
    limits: ColorLimits | None,
    page: str,
) -> dict[str, Any]:
    """Render one console view. ``view`` is a model index, both, or a difference."""
    if not fields:
        raise ValueError("当前没有可显示的全球结果")
    difference: Difference | None = None
    shown: tuple[DensityField, ...]
    diagnostics: list[str] = []
    if view == "both":
        if len(fields) != 2:
            raise ValueError("并列地图需要两个模型结果")
        shown = tuple(fields[:2])
        if page == "comparison":
            shown = (fields[0], fields[1])
    elif view.startswith("diff:"):
        if len(fields) != 2:
            raise ValueError("差值图需要两个模型结果")
        name = view.removeprefix("diff:")
        if name not in DIFFERENCE_KEYS:
            raise ValueError(f"未知差值类型 {name}")
        differences = compare_fields(fields[0], fields[1])
        difference = differences[DIFFERENCE_KEYS.index(name)]
        shown = (fields[0], fields[1])
    else:
        try:
            index = int(view)
        except ValueError as error:
            raise ValueError(f"未知视图 {view}") from error
        if not 0 <= index < len(fields):
            raise ValueError(f"未知视图 {view}")
        shown = (fields[index],)

    figure, warnings = draw_map(
        request,
        shown,
        scale=scale,
        projection=projection,
        difference=difference,
        color_limits=limits,
    )
    names = [str(field.calculation_metadata.get("model_name", field.model_id)) for field in shown]
    if page == "comparison" and len(names) == 2:
        diagnostics.append(f"A = {names[0]}，B = {names[1]}")
        if difference is not None:
            diagnostics.append(
                f"{difference.formula} · {difference.unit} · 屏蔽 {difference.masked_count} 点"
            )
    elif difference is None:
        diagnostics.append(
            f"{request.grid.shape[0]}×{request.grid.shape[1]}"
            f" · 每个模型 {request.grid.size:,} 点 · kg/m³"
        )
        diagnostics.extend(_stats(field) for field in shown)
    if warnings:
        diagnostics.extend(warnings)
    axes = _map_axes(figure)
    image, width, height = png_data_url(figure)
    return {
        "image": image,
        "width": width,
        "height": height,
        "axes": axes,
        "diagnostics": diagnostics,
        "warnings": list(warnings),
        "view": view,
        "scale": scale,
        "projection": projection,
        "pick": projection == "plate_carree",
    }


def globe_view(
    request: GridRequest,
    field: DensityField,
    *,
    scale: Scale,
    limits: ColorLimits | None,
) -> dict[str, Any]:
    """Bake the current field into the texture the interactive globe wraps."""
    texture = render_texture(request, field, scale=scale, color_limits=limits)
    label = "log₁₀(ρ / kg m⁻³)" if scale == "log10" else "ρ / kg m⁻³"
    ticks = [
        f"{texture.vmin + (texture.vmax - texture.vmin) * index / 4:.2f}" for index in range(5)
    ]
    colormap = colormaps[MAP_COLORMAP]
    colors: list[str] = []
    for position in np.linspace(0.0, 1.0, 11):
        red, green, blue = (round(channel * 255) for channel in colormap(position)[:3])
        colors.append(f"#{red:02x}{green:02x}{blue:02x}")
    return {
        "texture": "data:image/png;base64," + base64.b64encode(texture.png).decode("ascii"),
        "width": texture.width,
        "height": texture.height,
        "vmin": texture.vmin,
        "vmax": texture.vmax,
        "label": label,
        "ticks": ticks,
        "colors": colors,
        "model": str(field.calculation_metadata.get("model_name", field.model_id)),
        "time_utc": request.time_utc.isoformat().replace("+00:00", "Z"),
        "altitude_km": float(request.altitude_km),
        "warnings": list(texture.warnings),
    }


def series_view(fields: Sequence[DensityField], *, scale: TimeSeriesScale) -> dict[str, Any]:
    if not fields:
        raise ValueError("当前没有可显示的时间序列")
    figure = draw_time_series(fields, scale=scale)
    reference = fields[0]
    first = cast(datetime, reference.time_utc.flat[0])
    last = cast(datetime, reference.time_utc.flat[-1])
    diagnostics = [
        f"{reference.time_utc.size:,} 个 UTC 采样点 · {first.isoformat()} 至 {last.isoformat()}"
        " · kg/m³"
    ]
    for field in fields:
        values = np.asarray(field.density_kg_m3)
        name = field.calculation_metadata.get("model_name", field.model_id)
        diagnostics.append(
            f"{name} · 最小 {values.min():.6g} · 最大 {values.max():.6g} · 均值 {values.mean():.6g}"
        )
    image, width, height = png_data_url(figure)
    return {"image": image, "width": width, "height": height, "diagnostics": diagnostics}


def section_view(
    fields: Sequence[DensityField],
    *,
    axis: SectionAxis,
    scale: SectionScale,
) -> dict[str, Any]:
    """Render a fixed-longitude or fixed-latitude UTC section as inline PNG."""
    if not fields:
        raise ValueError("当前没有可显示的时变剖面")
    figure = draw_section(fields, axis=axis, scale=scale)
    reference = fields[0]
    times = reference.time_utc[:, 0]
    first = cast(datetime, times[0])
    last = cast(datetime, times[-1])
    count = reference.request.shape[1]
    coordinate = "纬度" if axis == "latitude" else "经度"
    diagnostics = [
        f"{times.size:,} 个 UTC 采样点 · {first.isoformat()} 至 {last.isoformat()}"
        f" · {count} 个{coordinate}格点 · kg/m³"
    ]
    for field in fields:
        values = np.asarray(field.density_kg_m3)
        name = field.calculation_metadata.get("model_name", field.model_id)
        diagnostics.append(
            f"{name} · 最小 {values.min():.6g} · 最大 {values.max():.6g} · 均值 {values.mean():.6g}"
        )
    image, width, height = png_data_url(figure)
    return {
        "image": image,
        "width": width,
        "height": height,
        "diagnostics": diagnostics,
        "axis": axis,
        "scale": scale,
    }


_NICE_TIME_STEPS = (
    300,
    900,
    1800,
    3600,
    7200,
    10800,
    21600,
    43200,
    86400,
    172800,
    259200,
    604800,
    864000,
    1209600,
    1296000,
    2592000,
    5184000,
    7776000,
    15552000,
    31536000,
)
_CJK_FONT_CANDIDATES = (
    "PingFang SC",
    "Microsoft YaHei",
    "Noto Sans CJK SC",
    "Source Han Sans SC",
    "Heiti SC",
    "Arial Unicode MS",
    "WenQuanYi Zen Hei",
)


@lru_cache(maxsize=1)
def _cjk_font() -> str | None:
    available = {font.name for font in font_manager.fontManager.ttflist}
    return next((name for name in _CJK_FONT_CANDIDATES if name in available), None)


class _UniformTimeLocator(mticker.Locator):
    """Ticks at a fixed real-time step, independent of month and year breaks."""

    def __init__(self, start: datetime, end: datetime) -> None:
        span = (end - start).total_seconds()
        self.step_seconds = next(
            (step for step in _NICE_TIME_STEPS if span / step <= 9), _NICE_TIME_STEPS[-1]
        )
        first = mdates.date2num(start)  # type: ignore[no-untyped-call]
        last = mdates.date2num(end)  # type: ignore[no-untyped-call]
        if self.step_seconds >= 86400:
            anchor = math.ceil(first)
        else:
            midnight = math.floor(first)
            offset = (first - midnight) * 86400
            anchor = midnight + math.ceil(offset / self.step_seconds) * self.step_seconds / 86400
        self.anchor = first if anchor > last else anchor
        self.last = last

    def __call__(self) -> list[float]:
        step = self.step_seconds / 86400
        count = int(math.floor((self.last - self.anchor) / step)) + 1
        return [self.anchor + index * step for index in range(max(count, 0))]


class _TwoLineDateFormatter(mticker.Formatter):
    """Month/date on two lines; the year appears at the first tick and each January."""

    def __init__(self, step_seconds: int) -> None:
        self.step_seconds = step_seconds
        self.font = _cjk_font()

    def __call__(self, x: float, pos: int | None = None) -> str:
        moment = mdates.num2date(x, tz=UTC)  # type: ignore[no-untyped-call]
        if self.step_seconds < 86400:
            return f"{moment:%m-%d}\n{moment:%H:%M}"
        if self.step_seconds >= 300 * 86400:
            head = f"{moment.year}年" if self.font else f"{moment.year}"
            tail = f"{moment.month}月" if self.font else f"{moment:%b}"
            return f"{head}\n{tail}"
        month = f"{moment.month}月" if self.font else f"{moment:%b}"
        previous = moment - timedelta(seconds=self.step_seconds)
        if pos == 0 or previous.year != moment.year:
            month = (
                f"{moment.year}年{moment.month}月" if self.font else f"{moment:%b} {moment.year}"
            )
        day = f"{moment.day:02d}日" if self.font else f"{moment.day:02d}"
        return f"{month}\n{day}"


def _parameter_rows(series: Sequence[Series]) -> list[tuple[str, list[Series]]]:
    """Group plotted lines by parameter, keeping the order they arrived in."""
    rows: dict[str, list[Series]] = {}
    for item in series:
        rows.setdefault(item.parameter, []).append(item)
    return list(rows.items())


def browse_figure(result: BrowseResult, window: TimeWindow) -> Figure:
    """One subplot row per parameter, all sharing the requested UTC window."""
    rows = _parameter_rows(result.series)
    count = len(rows)
    row_height = 1.55 if count <= 8 else max(0.95, 12.4 / count)
    figure = Figure(figsize=(7.6, max(3.0, 1.0 + count * row_height + 1.0)), layout="constrained")
    shared: Axes | None = None
    locator = _UniformTimeLocator(window.start, window.end)
    formatter = _TwoLineDateFormatter(locator.step_seconds)
    for position, (parameter, items) in enumerate(rows, start=1):
        axis = figure.add_subplot(count, 1, position, sharex=shared)
        if shared is None:
            shared = axis
        axis.set_title(
            parameter, loc="left", fontsize=10.5, fontweight="bold", pad=7, color="#1b2430"
        )
        axis.set_ylabel(items[0].unit, fontsize=8, color="#4a5766", labelpad=4)
        axis.tick_params(axis="both", labelsize=7.5, colors="#5f6b7a", length=3, width=0.7)
        axis.tick_params(labelbottom=position == count)
        axis.xaxis.set_major_locator(locator)
        axis.xaxis.set_major_formatter(formatter)
        axis.grid(True, axis="y", color="#c3cbd6", linewidth=0.6, alpha=0.6)
        axis.grid(True, axis="x", color="#dde3ea", linewidth=0.5, alpha=0.6)
        axis.set_axisbelow(True)
        axis.margins(y=0.12)
        for side in ("top", "right"):
            axis.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            axis.spines[side].set_color("#c3cbd6")
            axis.spines[side].set_linewidth(0.8)
        for item in items:
            dense = len(item.values) > 4000
            axis.plot(
                item.times,
                item.values,
                linewidth=1.1,
                marker=None if dense else ".",
                markersize=3,
                label=item.label,
            )
        axis.legend(
            fontsize=7,
            loc="lower right",
            bbox_to_anchor=(1.0, 1.0),
            ncol=min(len(items), 2),
            frameon=False,
            handlelength=1.6,
            columnspacing=1.2,
            borderaxespad=0.1,
            labelcolor="#4a5766",
        )
    if shared is not None:
        # The axis always spans the requested window, even where a series has no
        # samples: cropping to the data extent would hide the configured end date.
        shared.set_xlim(
            mdates.date2num(window.start),  # type: ignore[no-untyped-call]
            mdates.date2num(window.end),  # type: ignore[no-untyped-call]
        )
        if formatter.font:
            for axis in figure.axes:
                for label in axis.get_xticklabels():
                    label.set_fontfamily(formatter.font)
        figure.supxlabel(
            "时间（UTC）" if formatter.font else "Time (UTC)",
            fontsize=8,
            color="#4a5766",
            fontfamily=formatter.font or "sans-serif",
        )
    return figure


def browse_view(result: BrowseResult, window: TimeWindow) -> dict[str, Any]:
    if not result.series:
        return {"image": None, "width": 0, "height": 0, "axes": []}
    figure = browse_figure(result, window)
    image, width, height = png_data_url(figure)
    axes: list[dict[str, Any]] = []
    for axis, (parameter, items) in zip(figure.axes, _parameter_rows(result.series), strict=True):
        position = axis.get_position()
        axes.append(
            {
                "parameter": parameter,
                "unit": items[0].unit,
                "bbox": [
                    round(float(position.x0 * width), 2),
                    round(float((1 - position.y1) * height), 2),
                    round(float(position.width * width), 2),
                    round(float(position.height * height), 2),
                ],
            }
        )
    return {"image": image, "width": width, "height": height, "axes": axes}
