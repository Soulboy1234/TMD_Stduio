"""Matplotlib figures for fixed-longitude and fixed-latitude UTC sections."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Literal, cast

import numpy as np
from matplotlib import colormaps
from matplotlib import dates as mdates
from matplotlib.axes import Axes
from matplotlib.colors import Normalize
from matplotlib.dates import AutoDateLocator, ConciseDateFormatter
from matplotlib.figure import Figure
from numpy.typing import NDArray

from thermodensity.core.schemas import DensityField
from thermodensity.visualization.density_map import (
    MAP_COLORMAP,
    ColorLimits,
    validate_color_limits,
)

SectionAxis = Literal["latitude", "longitude"]
SectionScale = Literal["log10", "linear"]
#: 差值有正负：以 0 为中心的红蓝发散色标，正为暖色、负为冷色。
DIVERGING_COLORMAP = "RdBu_r"
COORDINATE_LABELS = {
    "latitude": "Geographic latitude [°]",
    "longitude": "Geographic longitude [°]",
}


def _aligned(
    fields: Sequence[DensityField], axis: SectionAxis
) -> tuple[list[datetime], NDArray[np.float64], float]:
    """Check that every field is the same section and return its shared axes."""
    if not fields:
        raise ValueError("At least one density section is required")
    reference = fields[0]
    if len(reference.request.shape) != 2:
        raise ValueError("A density section requires a two-dimensional request")
    times = cast(list[datetime], reference.time_utc[:, 0].tolist())
    if axis == "latitude":
        coordinates = np.asarray(reference.latitude_deg[0, :])
        fixed = float(reference.longitude_deg[0, 0])
        expected_latitude = np.broadcast_to(coordinates[None, :], reference.request.shape)
        expected_longitude = np.full(reference.request.shape, fixed)
    else:
        coordinates = np.asarray(reference.longitude_deg[0, :])
        fixed = float(reference.latitude_deg[0, 0])
        expected_latitude = np.full(reference.request.shape, fixed)
        expected_longitude = np.broadcast_to(coordinates[None, :], reference.request.shape)
    for field in fields:
        if (
            field.request.shape != reference.request.shape
            or not np.array_equal(field.time_utc[:, 0], reference.time_utc[:, 0])
            or not np.array_equal(field.altitude_km, reference.altitude_km)
            or not np.array_equal(field.latitude_deg, expected_latitude)
            or not np.array_equal(field.longitude_deg, expected_longitude)
        ):
            raise ValueError(
                "Density sections must share the same UTC axis, section line and altitude"
            )
    return times, coordinates, fixed


def _time_edges(times: Sequence[datetime]) -> list[datetime]:
    if len(times) == 1:
        return [times[0] - timedelta(minutes=30), times[0] + timedelta(minutes=30)]
    edges = [times[0] - (times[1] - times[0]) / 2]
    edges.extend(
        times[index] + (times[index + 1] - times[index]) / 2 for index in range(len(times) - 1)
    )
    edges.append(times[-1] + (times[-1] - times[-2]) / 2)
    return edges


def _coordinate_edges(axis: SectionAxis, coordinates: NDArray[np.float64]) -> NDArray[np.float64]:
    lower, upper = (-90.0, 90.0) if axis == "latitude" else (-180.0, 180.0)
    return np.concatenate(([lower], (coordinates[:-1] + coordinates[1:]) / 2, [upper]))


def draw_section(
    fields: Sequence[DensityField],
    *,
    axis: SectionAxis,
    scale: SectionScale = "log10",
    color_limits: ColorLimits | None = None,
    titles: Sequence[str] | None = None,
) -> Figure:
    """Draw one panel per model with a shared density color scale."""
    if axis not in ("latitude", "longitude"):
        raise ValueError("Unsupported density section axis")
    if scale not in ("log10", "linear"):
        raise ValueError("Unsupported density section scale")
    if titles is not None and len(titles) != len(fields):
        raise ValueError("A section needs one title per displayed field")
    times, coordinates, fixed = _aligned(fields, axis)
    values = [np.asarray(field.density_kg_m3) for field in fields]
    if scale == "log10":
        values = [np.log10(data) for data in values]
        label = "log₁₀(ρ / kg m⁻³)"
    else:
        label = "Mass density [kg m⁻³]"
    lower = min(float(data.min()) for data in values)
    upper = max(float(data.max()) for data in values)
    if lower == upper:
        padding = abs(lower) * 0.01 or 0.01
        lower, upper = lower - padding, upper + padding
    if color_limits is not None:
        lower, upper = validate_color_limits(color_limits)
    norm = Normalize(lower, upper)
    stamps = _time_edges(times)
    positions = mdates.date2num(stamps)  # type: ignore[no-untyped-call]
    edges = _coordinate_edges(axis, coordinates)
    figure = Figure(figsize=(7.6 * len(fields), 4.9), layout="constrained")
    where = "longitude" if axis == "latitude" else "latitude"
    heading = f"{times[0]:%Y-%m-%d %H:%M} → {times[-1]:%Y-%m-%d %H:%M} UTC"
    detail = f"{fixed:.4f}° {where}, {float(fields[0].altitude_km.flat[0]):g} km geometric altitude"
    # 单栏只有 7.6 in 宽，整行标题会超出画布；多栏保持一行便于横向比较。
    figure.suptitle(
        f"{heading}   |   {detail}" if len(fields) > 1 else f"{heading}\n{detail}",
        fontsize=12,
    )
    panels: list[Axes] = []
    mesh = None
    for index, (field, data) in enumerate(zip(fields, values, strict=True), start=1):
        panel = figure.add_subplot(1, len(fields), index)
        panels.append(panel)
        name = str(field.calculation_metadata.get("model_name", field.model_id))
        caption = titles[index - 1] if titles is not None else f"{name} · {axis}–time section"
        panel.set_title(caption)
        mesh = panel.pcolormesh(
            positions,
            edges,
            data.T,
            cmap=MAP_COLORMAP,
            norm=norm,
            shading="flat",
        )
        panel.set_xlabel("UTC")
        panel.set_ylabel(COORDINATE_LABELS[axis])
        locator = AutoDateLocator()  # type: ignore[no-untyped-call]
        panel.xaxis.set_major_locator(locator)
        panel.xaxis.set_major_formatter(ConciseDateFormatter(locator))  # type: ignore[no-untyped-call]
        panel.set_yticks(np.arange(-90, 91, 30) if axis == "latitude" else np.arange(-180, 181, 60))
        panel.set_xlim(float(positions[0]), float(positions[-1]))
        panel.set_ylim(float(edges[0]), float(edges[-1]))
        panel.grid(True, linestyle=":", linewidth=0.6, alpha=0.65)
        panel.set_axisbelow(True)
    assert mesh is not None
    bar = figure.colorbar(mesh, ax=panels, orientation="horizontal", shrink=0.78, pad=0.10)
    bar.set_label(label)
    return figure


def draw_section_difference(
    fields: Sequence[DensityField],
    differences: Sequence[NDArray[np.float64]],
    *,
    axis: SectionAxis,
    label: str,
    heading: str | None = None,
    titles: Sequence[str] | None = None,
) -> Figure:
    """One panel per model, showing a signed difference on a symmetric color scale.

    ``fields`` supplies the shared geometry (the A group); ``differences`` holds
    ``A − B``-style values with the same shape. Both groups are already proven
    to share the UTC axis, section line, resolution and altitude, so the panels
    stay directly comparable. ``titles`` names a single explicit A/B pair; the
    panel text must stay ASCII because the bundled font has no CJK glyphs.
    以 0 为中心的对称范围让正负差值颜色可互换比较。
    """
    if not differences:
        raise ValueError("A section difference needs at least one model")
    if len(fields) != len(differences):
        raise ValueError("A section difference needs one field and one panel per model")
    if titles is not None and len(titles) != len(differences):
        raise ValueError("A section difference needs one title per panel")
    if axis not in ("latitude", "longitude"):
        raise ValueError("Unsupported density section axis")
    times, coordinates, fixed = _aligned(fields, axis)
    limit = max(
        (float(np.max(np.abs(data[np.isfinite(data)]))) if np.isfinite(data).any() else 0.0)
        for data in differences
    )
    limit = limit if limit > 0 else 1e-30
    norm = Normalize(-limit, limit)
    stamps = mdates.date2num(_time_edges(times))  # type: ignore[no-untyped-call]
    edges = _coordinate_edges(axis, coordinates)
    figure = Figure(figsize=(7.6 * len(differences), 4.9), layout="constrained")
    if heading is not None:
        figure.suptitle(heading, fontsize=12)
    panels: list[Axes] = []
    mesh = None
    colormap = colormaps[DIVERGING_COLORMAP]
    for index, (field, data) in enumerate(zip(fields, differences, strict=True), start=1):
        panel = figure.add_subplot(1, len(differences), index)
        panels.append(panel)
        name = str(field.calculation_metadata.get("model_name", field.model_id))
        panel.set_title(
            titles[index - 1] if titles is not None else f"{name} · difference {axis}–time section"
        )
        mesh = panel.pcolormesh(
            stamps,
            edges,
            np.asarray(data).T,
            cmap=colormap,
            norm=norm,
            shading="flat",
        )
        panel.set_xlabel("UTC")
        panel.set_ylabel(COORDINATE_LABELS[axis])
        locator = AutoDateLocator()  # type: ignore[no-untyped-call]
        panel.xaxis.set_major_locator(locator)
        panel.xaxis.set_major_formatter(ConciseDateFormatter(locator))  # type: ignore[no-untyped-call]
        panel.set_yticks(np.arange(-90, 91, 30) if axis == "latitude" else np.arange(-180, 181, 60))
        panel.set_xlim(float(stamps[0]), float(stamps[-1]))
        panel.set_ylim(float(edges[0]), float(edges[-1]))
        panel.grid(True, linestyle=":", linewidth=0.6, alpha=0.65)
        panel.set_axisbelow(True)
    assert mesh is not None
    bar = figure.colorbar(mesh, ax=panels, orientation="horizontal", shrink=0.78, pad=0.10)
    bar.set_label(label)
    where = "longitude" if axis == "latitude" else "latitude"
    figure.supxlabel(
        f"{times[0]:%Y-%m-%d %H:%M} → {times[-1]:%Y-%m-%d %H:%M} UTC · {fixed:.4f}° {where}",
        fontsize=8,
    )
    return figure
