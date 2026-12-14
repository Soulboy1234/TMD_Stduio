"""Render console figures as inline PNG data URLs using the Agg backend."""

from __future__ import annotations

import base64
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from io import BytesIO
from struct import unpack_from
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
from thermodensity.core.schemas import DensityField, FloatArray
from thermodensity.data.types import TimeWindow
from thermodensity.services.desktop_data import BrowseResult, Series
from thermodensity.visualization.density_map import (
    MAP_COLORMAP,
    ColorLimits,
    Projection,
    Scale,
    draw_map,
    validate_color_limits,
)
from thermodensity.visualization.density_section import (
    SectionAxis,
    SectionScale,
    draw_section,
    draw_section_difference,
)
from thermodensity.visualization.density_time_series import (
    SeriesCurve,
    TimeSeriesScale,
    draw_series_comparison,
    draw_series_difference,
    draw_time_series,
)
from thermodensity.visualization.globe import render_difference_texture, render_texture
from thermodensity.visualization.perturbation import draw_perturbation_deltas

PNG_DPI = 110
DIFFERENCE_KEYS = ("absolute", "relative", "log10")
DIFFERENCE_LABELS = {
    "absolute": "绝对差 A − B [kg m-3]",
    "relative": "相对差 100 × (A − B) / B [%]",
    "log10": "对数比 log10(A / B)",
}
#: 时序比较的叠加视图键；剖面比较的分面视图键。
SERIES_OVERLAY_VIEW = "overlay"
SECTION_PANELS_VIEW = "panels"
DIFFERENCE_VIEW_PREFIX = "diff:"
#: 差值纵轴说明：绝对值与百分比、对数比各自的语义不同，图与诊断行共用。
#: 图内文字只用拉丁字符与单位符号：matplotlib 默认字体没有中文字形，
#: 写入中文会在 PNG 上变成方框，中文解释统一放在诊断行里。
DIFFERENCE_AXIS_LABELS = {
    "absolute": "Δρ = A − B [kg m⁻³]",
    "relative": "100 × (A − B) / B [%]",
    "log10": "log10(A / B) [1]",
}
#: 扰动值的三种差值：对象是已保存的 Δρ，负值合法，相对差以 |ΔρB| 为分母。
PERTURBATION_DIFFERENCE_LABELS = {
    "absolute": "绝对差 ΔρA − ΔρB [kg m-3]",
    "relative": "相对差 100 × (ΔρA − ΔρB) / |ΔρB| [%]",
    "log10": "对数比 log10(|ΔρA| / |ΔρB|)",
}
PERTURBATION_DIFFERENCE_AXIS_LABELS = {
    "absolute": "Δρ_A − Δρ_B [kg m⁻³]",
    "relative": "100 × (Δρ_A − Δρ_B) / |Δρ_B| [%]",
    "log10": "log10(|Δρ_A| / |Δρ_B|) [1]",
}
#: 扰动值差值的屏蔽原因（键与 ``compare_perturbations()`` 的 ``invalid`` 一致）。
PERTURBATION_MASK_LABELS = {
    "nonfinite_value": "非有限扰动值",
    "zero_denominator": "分母为 0",
    "zero_numerator": "分子为 0",
    "nonfinite_result": "结果溢出",
}

#: Every 30° of longitude is labelled with the corresponding local time.
MERIDIAN_STEP_DEG = 30
MERIDIANS = tuple(range(-150, 180, MERIDIAN_STEP_DEG))
PARALLELS = (-60, -30, 0, 30, 60)
LOCAL_TIME_NOTE = (
    "经度标注下方为地方平太阳时：UTC + 经度 ÷ 15°，按经度换算，不是行政时区时间；"
    "跨越 UTC 日期时标注 +1d / −1d。"
)


def png_data_url(figure: Figure) -> tuple[str, int, int]:
    buffer = BytesIO()
    figure.savefig(buffer, format="png", dpi=PNG_DPI)
    png = buffer.getvalue()
    encoded = base64.b64encode(png).decode("ascii")
    # Read actual pixel dimensions from PNG IHDR (Agg can truncate fractional sizes).
    width, height = unpack_from(">II", png, 16)
    return f"data:image/png;base64,{encoded}", width, height


def _map_axes(figure: Figure) -> list[dict[str, Any]]:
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
    titles: Sequence[str] | None = None,
    heading: str | None = None,
) -> dict[str, Any]:
    """Render one console view. ``view`` is a model index, both, or a difference."""
    if not fields:
        raise ValueError("当前没有可显示的全球结果")
    difference: Difference | None = None
    shown: tuple[DensityField, ...]
    single: int | None = None
    diagnostics: list[str] = []
    if view == "both":
        if len(fields) != 2:
            raise ValueError("并列地图需要两个模型结果")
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
        single = index

    if titles is None:
        panel_titles = None
    elif single is not None:
        panel_titles = [titles[single]]
    else:
        panel_titles = list(titles[: len(shown)])

    figure, warnings = draw_map(
        request,
        shown,
        scale=scale,
        projection=projection,
        difference=difference,
        color_limits=limits,
        titles=panel_titles,
        heading=heading,
    )
    names = [str(field.calculation_metadata.get("model_name", field.model_id)) for field in shown]
    labels = list(panel_titles) if panel_titles is not None else names
    if page == "comparison" and len(labels) == 2:
        diagnostics.append(f"A = {labels[0]}，B = {labels[1]}")
        if difference is not None:
            diagnostics.append(
                f"{difference.formula} · {difference.unit} · 屏蔽 {difference.masked_count} 点"
            )
        elif not _same_time_and_altitude(fields[0], fields[1]):
            diagnostics.append("两份结果的 UTC 或高度不同，只提供并列图，不计算差值")
    elif difference is None:
        diagnostics.append(
            f"{request.grid.shape[0]}×{request.grid.shape[1]}"
            f" · 每个模型 {request.grid.size:,} 点 · kg/m³"
        )
        diagnostics.extend(_stats(field) for field in shown)
    if warnings:
        diagnostics.extend(warnings)
    # savefig recomputes constrained layout at PNG_DPI. Only its last draw has
    # the exact pixel bounds for the image on which the user clicks.
    canvas = FigureCanvasAgg(figure)
    axes: list[dict[str, Any]] = []

    def capture_axes(_event: Any) -> None:
        axes[:] = _map_axes(figure)

    connection = canvas.mpl_connect("draw_event", capture_axes)
    try:
        image, width, height = png_data_url(figure)
    finally:
        canvas.mpl_disconnect(connection)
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


def _same_time_and_altitude(left: DensityField, right: DensityField) -> bool:
    return bool(
        np.array_equal(left.time_utc, right.time_utc)
        and np.array_equal(left.altitude_km, right.altitude_km)
    )


def _longitude_label(value: float) -> str:
    if value == 0:
        return "0°"
    return f"{abs(value):g}°{'E' if value > 0 else 'W'}"


def local_mean_solar_time(utc: datetime, longitude: float) -> dict[str, Any]:
    """Local mean solar time at a meridian: UTC plus one hour per 15°.

    This is a coordinate-derived mean solar time, not an administrative time
    zone. The day offset is reported separately so a label near the date line
    cannot silently imply the wrong UTC date.
    """
    minutes = int(round(longitude * 4))
    moment = utc + timedelta(minutes=minutes)
    offset_days = (moment.date() - utc.date()).days
    sign = "+" if minutes >= 0 else "-"
    return {
        "longitude": float(longitude),
        "label": _longitude_label(longitude),
        "time": moment.strftime("%H:%M"),
        "date": moment.strftime("%m-%d"),
        "day_offset": offset_days,
        "utc_offset": f"UTC{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}",
    }


def _globe_annotations(moment: datetime) -> dict[str, Any]:
    return {
        "meridians": [local_mean_solar_time(moment, item) for item in MERIDIANS],
        "parallels": list(PARALLELS),
        "meridian_step_deg": MERIDIAN_STEP_DEG,
        "local_time_note": LOCAL_TIME_NOTE,
    }


def _globe_colors(vmin: float, vmax: float) -> tuple[list[str], list[str]]:
    span = vmax - vmin
    ticks = [f"{vmin + span * index / 4:.2f}" for index in range(5)]
    colormap = colormaps[MAP_COLORMAP]
    colors: list[str] = []
    for position in np.linspace(0.0, 1.0, 11):
        red, green, blue = (round(channel * 255) for channel in colormap(position)[:3])
        colors.append(f"#{red:02x}{green:02x}{blue:02x}")
    return ticks, colors


def _globe_payload(
    request: GridRequest,
    textures: Sequence[GlobeTextureItem],
    *,
    vmin: float,
    vmax: float,
    label: str,
    kind: str,
    difference: Difference | None = None,
) -> dict[str, Any]:
    """One globe response: one or two textures sharing scale and annotations."""
    ticks, colors = _globe_colors(vmin, vmax)
    items = [
        {
            "texture": item.texture,
            "model": item.model,
            "model_id": item.model_id,
            "run_id": item.run_id,
        }
        for item in textures
    ]
    return {
        "textures": items,
        # Kept for callers that only need the first texture.
        "texture": items[0]["texture"],
        "model": items[0]["model"],
        "model_id": items[0]["model_id"],
        "models": [item["model"] for item in items],
        "width": 2048,
        "height": 1024,
        "vmin": vmin,
        "vmax": vmax,
        "label": label,
        "ticks": ticks,
        "colors": colors,
        "kind": kind,
        "difference": (
            {
                "formula": difference.formula,
                "unit": difference.unit,
                "masked_count": difference.masked_count,
            }
            if difference is not None
            else None
        ),
        "time_utc": request.time_utc.isoformat().replace("+00:00", "Z"),
        "altitude_km": float(request.altitude_km),
        "warnings": [],
        **_globe_annotations(request.time_utc),
    }


@dataclass(frozen=True)
class GlobeTextureItem:
    texture: str
    model: str
    model_id: str
    run_id: str | None


def _texture_item(texture: Any, field: DensityField) -> GlobeTextureItem:
    return GlobeTextureItem(
        texture="data:image/png;base64," + base64.b64encode(texture.png).decode("ascii"),
        model=str(field.calculation_metadata.get("model_name", field.model_id)),
        model_id=field.model_id,
        run_id=field.run_id,
    )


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
    payload = _globe_payload(
        request,
        [_texture_item(texture, field)],
        vmin=texture.vmin,
        vmax=texture.vmax,
        label=label,
        kind="density",
    )
    payload["warnings"] = list(texture.warnings)
    return payload


def globe_compare_view(
    request: GridRequest,
    fields: Sequence[DensityField],
    *,
    scale: Scale,
    limits: ColorLimits | None,
) -> dict[str, Any]:
    """Two independent spheres with one shared colour scale."""
    if not fields:
        raise ValueError("当前没有可显示的全球结果")
    values = [
        np.log10(np.asarray(field.density_kg_m3, dtype=np.float64))
        if scale == "log10"
        else np.asarray(field.density_kg_m3, dtype=np.float64)
        for field in fields
    ]
    if limits is not None:
        lower, upper = validate_color_limits(limits)
    else:
        lower = min(float(np.min(item)) for item in values)
        upper = max(float(np.max(item)) for item in values)
        if not upper > lower:
            padding = abs(lower) * 0.01 or 0.01
            lower, upper = lower - padding, upper + padding
    textures = []
    warnings: list[str] = []
    for field in fields:
        texture = render_texture(request, field, scale=scale, color_limits=(lower, upper))
        warnings.extend(texture.warnings)
        textures.append(_texture_item(texture, field))
    label = "log₁₀(ρ / kg m⁻³)" if scale == "log10" else "ρ / kg m⁻³"
    payload = _globe_payload(
        request,
        textures,
        vmin=lower,
        vmax=upper,
        label=label,
        kind="density",
    )
    for item, field in zip(payload["textures"], fields, strict=True):
        item["annotations"] = _globe_annotations(cast(datetime, field.time_utc.flat[0]))
    payload["warnings"] = sorted(set(warnings))
    return payload


def globe_difference_view(
    request: GridRequest,
    difference: Difference,
) -> dict[str, Any]:
    """One globe whose texture is a two-model difference with a symmetric range."""
    texture = render_difference_texture(request, difference)
    payload = _globe_payload(
        request,
        [
            GlobeTextureItem(
                texture="data:image/png;base64," + base64.b64encode(texture.png).decode("ascii"),
                model=difference.name,
                model_id="difference",
                run_id=None,
            )
        ],
        vmin=texture.vmin,
        vmax=texture.vmax,
        label=f"{difference.formula} [{difference.unit}]",
        kind="difference",
        difference=difference,
    )
    payload["warnings"] = list(texture.warnings)
    return payload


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


def series_compare_view(
    items: Sequence[tuple[str, DensityField]],
    *,
    scale: TimeSeriesScale,
) -> dict[str, Any]:
    """Overlay retained series groups; each curve keeps its own UTC samples."""
    if not items:
        raise ValueError("当前没有可比较的时间序列")
    model_order: list[str] = []
    curves: list[SeriesCurve] = []
    for group, (group_label, field) in enumerate(items):
        if field.model_id not in model_order:
            model_order.append(field.model_id)
        name = str(field.calculation_metadata.get("model_name", field.model_id))
        curves.append(
            SeriesCurve(
                label=f"{group_label} · {name}",
                times=field.time_utc.reshape(-1).tolist(),
                values=np.asarray(field.density_kg_m3),
                group=group,
                color_index=model_order.index(field.model_id),
            )
        )
    reference = items[0][1]
    same_place = all(
        np.array_equal(field.latitude_deg, reference.latitude_deg)
        and np.array_equal(field.longitude_deg, reference.longitude_deg)
        and np.array_equal(field.altitude_km, reference.altitude_km)
        for _label, field in items
    )
    if same_place:
        title = (
            f"{float(reference.latitude_deg.flat[0]):.4f}° latitude, "
            f"{float(reference.longitude_deg.flat[0]):.4f}° longitude, "
            f"{float(reference.altitude_km.flat[0]):g} km geometric altitude"
        )
    else:
        title = "Overlay of retained results · position and altitude per curve source"
    figure = draw_series_comparison(curves, scale=scale, title=title)
    groups = list(dict.fromkeys(label for label, _field in items))
    diagnostics = [
        f"{len(items)} 条曲线 · {len(groups)} 组结果 · 各自保留原始 UTC 采样，未插值对齐"
    ]
    for label, field in items:
        times = field.time_utc.reshape(-1)
        values = np.asarray(field.density_kg_m3)
        name = str(field.calculation_metadata.get("model_name", field.model_id))
        diagnostics.append(
            f"{label} · {name} · {cast(datetime, times[0]).isoformat()} 至 "
            f"{cast(datetime, times[-1]).isoformat()} · 最小 {values.min():.6g} · "
            f"最大 {values.max():.6g}"
        )
    image, width, height = png_data_url(figure)
    return {
        "image": image,
        "width": width,
        "height": height,
        "diagnostics": diagnostics,
        "mode": "compare",
        "groups": groups,
        "curves": len(items),
    }


def series_perturbation_view(
    items: Sequence[tuple[str, DensityField, FloatArray]],
    *,
    notes: Sequence[str] = (),
) -> dict[str, Any]:
    """Overlay saved Δρ arrays for the selected series result groups.

    ``items`` carries a group caption, the field whose UTC axis is drawn and
    the Δρ array already validated against that field. Curves are linear with a
    zero baseline; the A/B difference of Δρ is a separate view
    (:func:`series_perturbation_difference_view`).
    """
    if not items:
        raise ValueError("当前没有可比较的扰动值")
    model_order: list[str] = []
    curves: list[SeriesCurve] = []
    for group, (group_label, field, delta) in enumerate(items):
        if field.model_id not in model_order:
            model_order.append(field.model_id)
        name = str(field.calculation_metadata.get("model_name", field.model_id))
        curves.append(
            SeriesCurve(
                label=f"{group_label} · {name} · Δρ",
                times=field.time_utc.reshape(-1).tolist(),
                values=np.asarray(delta, dtype=float),
                group=group,
                color_index=model_order.index(field.model_id),
            )
        )
    reference = items[0][1]
    same_place = all(
        np.array_equal(field.latitude_deg, reference.latitude_deg)
        and np.array_equal(field.longitude_deg, reference.longitude_deg)
        and np.array_equal(field.altitude_km, reference.altitude_km)
        for _label, field, _delta in items
    )
    if same_place:
        title = (
            f"{float(reference.latitude_deg.flat[0]):.4f}° latitude, "
            f"{float(reference.longitude_deg.flat[0]):.4f}° longitude, "
            f"{float(reference.altitude_km.flat[0]):g} km geometric altitude"
        )
    else:
        title = "Overlay of saved perturbations · position and altitude per curve source"
    figure = draw_series_comparison(
        curves,
        scale="linear",
        title=title,
        ylabel="Δρ = ρ − ρ_ref [kg m⁻³]",
        zero_line=True,
    )
    diagnostics = [
        f"{len(items)} 条 Δρ 曲线 · 纵轴固定线性并画出零基准线 · "
        "每条曲线保留自身 UTC 采样，未插值对齐",
        *notes,
    ]
    for _label, field, delta in items:
        values = np.asarray(delta, dtype=float)
        name = str(field.calculation_metadata.get("model_name", field.model_id))
        diagnostics.append(
            f"{name} · Δρ 最小 {values.min():.6g} · 最大 {values.max():.6g} · "
            f"均值 {values.mean():.6g} kg/m³"
        )
    image, width, height = png_data_url(figure)
    return {
        "image": image,
        "width": width,
        "height": height,
        "diagnostics": diagnostics,
        "mode": "perturbation",
        "view": SERIES_OVERLAY_VIEW,
        "curves": len(items),
    }


def section_perturbation_view(
    items: Sequence[tuple[str, DensityField, FloatArray]],
    *,
    axis: SectionAxis,
    notes: Sequence[str] = (),
) -> dict[str, Any]:
    """Draw saved Δρ sections side by side, one panel per model.

    Δρ 已经是「当前结果 − 平静参考」，并列分面只比较各模型自己的扰动幅度；
    若要比较 A 与 B 的差值，走 :func:`section_perturbation_difference_view`。
    各分面共用同一对称发散色标，色标以 0 为中心，才能横向比较正负扰动的量级；
    ``items`` 里的数组由调用方核对过形状与坐标，不会被套到别的运行上。
    """
    if not items:
        raise ValueError("当前没有可比较的扰动值")
    fields = [field for _label, field, _delta in items]
    deltas = [np.asarray(delta, dtype=float) for _label, _field, delta in items]
    figure = draw_perturbation_deltas(fields, deltas, axis=axis)
    diagnostics = [
        f"{len(items)} 个 Δρ 剖面分面 · 共用对称发散色标 · 零值居中 · "
        "可切到 Δρ 的绝对差、相对差与对数比视图",
        *notes,
    ]
    for _label, field, delta in items:
        values = np.asarray(delta, dtype=float)
        name = str(field.calculation_metadata.get("model_name", field.model_id))
        diagnostics.append(
            f"{name} · Δρ 最小 {values.min():.6g} · 最大 {values.max():.6g} · "
            f"均值 {values.mean():.6g} kg/m³"
        )
    image, width, height = png_data_url(figure)
    return {
        "image": image,
        "width": width,
        "height": height,
        "diagnostics": diagnostics,
        "mode": "perturbation",
        "view": SECTION_PANELS_VIEW,
        "panels": len(items),
    }


def _perturbation_difference_diagnostics(
    difference: Difference,
    *,
    label_a: str,
    label_b: str,
    surface: str,
) -> list[str]:
    """Explain which formula ran, what it was run on, and what got masked."""
    values = np.asarray(difference.values, dtype=float)
    valid = values[np.isfinite(values)]
    reasons = "、".join(
        f"{PERTURBATION_MASK_LABELS.get(reason, reason)} {count:,}"
        for reason, count in sorted(difference.invalid.items())
    )
    lines = [
        f"A = {label_a}，B = {label_b}；{difference.formula} [{difference.unit}]",
        f"{surface}差值对象是两侧已保存的 Δρ，不是密度本身；"
        "绝对差保留全部有限配对，相对差以 |ΔρB| 为分母，对数比取幅度比。",
        f"屏蔽 {difference.masked_count:,} 点" + (f"（{reasons}）" if reasons else ""),
    ]
    if valid.size:
        lines.append(
            f"Δρ 差值 最小 {valid.min():.6g} · 最大 {valid.max():.6g} · 均值 {valid.mean():.6g}"
        )
    else:
        lines.append("全部点被屏蔽，图中没有可绘制的 Δρ 差值")
    return lines


def series_perturbation_difference_view(
    field_a: DensityField,
    field_b: DensityField,
    difference: Difference,
    *,
    key: str,
    label_a: str,
    label_b: str,
) -> dict[str, Any]:
    """One curve: the chosen difference of two saved Δρ series."""
    name_a = str(field_a.calculation_metadata.get("model_name", field_a.model_id))
    name_b = str(field_b.calculation_metadata.get("model_name", field_b.model_id))
    curve = SeriesCurve(
        label=f"{name_a} − {name_b}",
        times=field_a.time_utc.reshape(-1).tolist(),
        values=np.asarray(difference.values),
        group=0,
        color_index=0,
    )
    title = (
        f"{float(field_a.latitude_deg.flat[0]):.4f}° latitude, "
        f"{float(field_a.longitude_deg.flat[0]):.4f}° longitude, "
        f"{float(field_a.altitude_km.flat[0]):g} km geometric altitude · saved Δρ"
    )
    figure = draw_series_difference(
        [curve],
        unit=difference.unit,
        title=title,
        ylabel=PERTURBATION_DIFFERENCE_AXIS_LABELS[key],
    )
    diagnostics = _perturbation_difference_diagnostics(
        difference,
        label_a=label_a,
        label_b=label_b,
        surface="两侧 UTC 采样、位置与高度一致，",
    )
    image, width, height = png_data_url(figure)
    return {
        "image": image,
        "width": width,
        "height": height,
        "diagnostics": diagnostics,
        "mode": "difference",
        "view": f"{DIFFERENCE_VIEW_PREFIX}{key}",
        "formula": difference.formula,
        "unit": difference.unit,
        "curves": 1,
    }


def section_perturbation_difference_view(
    field_a: DensityField,
    field_b: DensityField,
    difference: Difference,
    *,
    key: str,
    axis: SectionAxis,
    label_a: str,
    label_b: str,
) -> dict[str, Any]:
    """One panel: the chosen difference of two saved Δρ sections."""
    where = "longitude" if axis == "latitude" else "latitude"
    fixed = float(field_a.longitude_deg[0, 0] if axis == "latitude" else field_a.latitude_deg[0, 0])
    name_a = str(field_a.calculation_metadata.get("model_name", field_a.model_id))
    name_b = str(field_b.calculation_metadata.get("model_name", field_b.model_id))
    heading = (
        f"A = {label_a}   |   B = {label_b}   |   saved Δρ   |   "
        f"{fixed:.4f}° {where}, {float(field_a.altitude_km.flat[0]):g} km geometric altitude"
    )
    titles = [f"{name_a} − {name_b} · Δρ difference {axis}–time section"]
    figure = draw_section_difference(
        [field_a],
        [np.asarray(difference.values)],
        axis=axis,
        label=PERTURBATION_DIFFERENCE_AXIS_LABELS[key],
        heading=heading,
        titles=titles,
    )
    diagnostics = _perturbation_difference_diagnostics(
        difference,
        label_a=label_a,
        label_b=label_b,
        surface="两条剖面同轴、同线、同高度，",
    )
    image, width, height = png_data_url(figure)
    return {
        "image": image,
        "width": width,
        "height": height,
        "diagnostics": diagnostics,
        "axis": axis,
        "mode": "difference",
        "view": f"{DIFFERENCE_VIEW_PREFIX}{key}",
        "formula": difference.formula,
        "unit": difference.unit,
        "panels": 1,
    }


def _difference_pairs(
    fields_a: Sequence[DensityField],
    fields_b: Sequence[DensityField],
    *,
    key: str,
    require_same_model: bool = True,
) -> list[tuple[DensityField, Difference]]:
    """Pair the two result groups by model and apply the shared difference kernel."""
    if key not in DIFFERENCE_KEYS:
        raise ValueError(f"未知差值类型 {key}")
    if len(fields_a) != len(fields_b) or not fields_a:
        raise ValueError("差值视图要求两组结果包含相同的模型")
    pairs: list[tuple[DensityField, Difference]] = []
    for left, right in zip(fields_a, fields_b, strict=True):
        if require_same_model and left.model_id != right.model_id:
            raise ValueError("差值视图要求两组结果按同一模型逐一配对")
        pairs.append((left, compare_fields(left, right)[DIFFERENCE_KEYS.index(key)]))
    return pairs


def _difference_diagnostics(
    pairs: Sequence[tuple[DensityField, Difference]],
    *,
    key: str,
    label_a: str,
    label_b: str,
    surface: str,
) -> list[str]:
    first = pairs[0][1]
    lines = [
        f"A = {label_a}，B = {label_b}；{first.formula} [{first.unit}]",
        f"{surface}复用同一差值掩膜：非有限或负密度、"
        f"B = 0 的分母与溢出的百分比均不计入；差值图纵轴固定线性。",
    ]
    for field, difference in pairs:
        name = str(field.calculation_metadata.get("model_name", field.model_id))
        lines.append(f"{name} · 屏蔽 {difference.masked_count:,} 点")
    if first.masked_count:
        reasons = "、".join(
            f"{reason} {count:,}" for reason, count in sorted(first.invalid.items())
        )
        role = "A 模型" if len(pairs) == 1 else "A 组首模型"
        lines.append(f"屏蔽原因（{role}）：{reasons}")
    return lines


def series_difference_view(
    fields_a: Sequence[DensityField],
    fields_b: Sequence[DensityField],
    *,
    key: str,
    label_a: str,
    label_b: str,
    single_pair: bool = False,
) -> dict[str, Any]:
    """Absolute, relative or log difference of two aligned series results.

    ``single_pair`` compares one explicitly chosen A/B model pair and labels the
    curve ``model A − model B``. Without it, two groups are paired model by
    model, which is the retained behaviour for callers that do not pass picks.
    """
    pairs = _difference_pairs(fields_a, fields_b, key=key, require_same_model=not single_pair)
    curves = []
    for index, (field, difference) in enumerate(pairs):
        name = str(field.calculation_metadata.get("model_name", field.model_id))
        if single_pair:
            other = fields_b[index]
            other_name = str(other.calculation_metadata.get("model_name", other.model_id))
            label = f"{name} − {other_name}"
        else:
            label = f"{name} · {difference.name}"
        curves.append(
            SeriesCurve(
                label=label,
                times=field.time_utc.reshape(-1).tolist(),
                values=np.asarray(difference.values),
                group=0,
                color_index=index,
            )
        )
    reference = fields_a[0]
    title = (
        f"{float(reference.latitude_deg.flat[0]):.4f}° latitude, "
        f"{float(reference.longitude_deg.flat[0]):.4f}° longitude, "
        f"{float(reference.altitude_km.flat[0]):g} km geometric altitude"
    )
    figure = draw_series_difference(
        curves,
        unit=pairs[0][1].unit,
        title=title,
        ylabel=DIFFERENCE_AXIS_LABELS[key],
    )
    diagnostics = _difference_diagnostics(
        pairs, key=key, label_a=label_a, label_b=label_b, surface="两组 UTC 采样与位置一致，"
    )
    image, width, height = png_data_url(figure)
    return {
        "image": image,
        "width": width,
        "height": height,
        "diagnostics": diagnostics,
        "mode": "difference",
        "view": f"{DIFFERENCE_VIEW_PREFIX}{key}",
        "formula": pairs[0][1].formula,
        "unit": pairs[0][1].unit,
        "curves": len(curves),
    }


def section_difference_view(
    fields_a: Sequence[DensityField],
    fields_b: Sequence[DensityField],
    *,
    key: str,
    axis: SectionAxis,
    label_a: str,
    label_b: str,
    single_pair: bool = False,
) -> dict[str, Any]:
    """Absolute, relative or log difference of two aligned section results.

    ``single_pair`` compares one explicitly chosen A/B model pair, mirroring the
    time-series pane: the panel is titled ``model A − model B`` and the two
    fields need not come from a model-by-model pairing of two result groups.
    """
    pairs = _difference_pairs(fields_a, fields_b, key=key, require_same_model=not single_pair)
    fields = [field for field, _difference in pairs]
    differences = [np.asarray(difference.values) for _field, difference in pairs]
    reference = fields[0]
    where = "longitude" if axis == "latitude" else "latitude"
    fixed = float(
        reference.longitude_deg[0, 0] if axis == "latitude" else reference.latitude_deg[0, 0]
    )
    heading = (
        f"A = {label_a}   |   B = {label_b}   |   "
        f"{fixed:.4f}° {where}, {float(reference.altitude_km.flat[0]):g} km geometric altitude"
    )
    titles = None
    if single_pair:
        name_a = str(fields_a[0].calculation_metadata.get("model_name", fields_a[0].model_id))
        name_b = str(fields_b[0].calculation_metadata.get("model_name", fields_b[0].model_id))
        titles = [f"{name_a} − {name_b} · difference {axis}–time section"]
    figure = draw_section_difference(
        fields,
        differences,
        axis=axis,
        label=DIFFERENCE_AXIS_LABELS[key],
        heading=heading,
        titles=titles,
    )
    diagnostics = _difference_diagnostics(
        pairs, key=key, label_a=label_a, label_b=label_b, surface="两组剖面同轴、同线、同高度，"
    )
    image, width, height = png_data_url(figure)
    return {
        "image": image,
        "width": width,
        "height": height,
        "diagnostics": diagnostics,
        "axis": axis,
        "mode": "difference",
        "view": f"{DIFFERENCE_VIEW_PREFIX}{key}",
        "formula": pairs[0][1].formula,
        "unit": pairs[0][1].unit,
        "panels": len(fields),
    }


def section_view(
    fields: Sequence[DensityField],
    *,
    axis: SectionAxis,
    scale: SectionScale,
    titles: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Render a fixed-longitude or fixed-latitude UTC section as inline PNG."""
    if not fields:
        raise ValueError("当前没有可显示的时变剖面")
    figure = draw_section(fields, axis=axis, scale=scale, titles=titles)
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
        "titles": list(titles) if titles is not None else None,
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
