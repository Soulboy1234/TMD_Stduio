"""Density perturbation against a quiet reference run, for series and sections."""

from collections.abc import Sequence
from datetime import datetime
from typing import cast

import numpy as np
from matplotlib import colormaps
from matplotlib import dates as mdates
from matplotlib.axes import Axes
from matplotlib.colors import Normalize
from matplotlib.dates import AutoDateLocator, ConciseDateFormatter
from matplotlib.figure import Figure
from numpy.typing import NDArray

from thermodensity.core.schemas import DensityField
from thermodensity.visualization.density_section import (
    COORDINATE_LABELS,
    DIVERGING_COLORMAP,
    SectionAxis,
    _coordinate_edges,
    _time_edges,
)

#: 红升蓝降：正扰动为暖色，负扰动为冷色，与中文语境的红涨绿跌不冲突。
PERTURBATION_COLORMAP = DIVERGING_COLORMAP


def _delta(current: DensityField, reference: DensityField) -> NDArray[np.float64]:
    """Subtract after proving both runs share every coordinate."""
    if current.request.shape != reference.request.shape:
        raise ValueError("Perturbation requires matching result shapes")
    for name in ("time_utc", "altitude_km", "latitude_deg", "longitude_deg"):
        if not np.array_equal(getattr(current.request, name), getattr(reference.request, name)):
            raise ValueError("Perturbation requires the same UTC axis and space coordinates")
    if current.model_id != reference.model_id:
        raise ValueError("Perturbation requires the same model on both runs")
    return np.asarray(current.density_kg_m3, dtype=np.float64) - np.asarray(
        reference.density_kg_m3, dtype=np.float64
    )


def _series(fields: Sequence[DensityField], deltas: Sequence[NDArray[np.float64]]) -> Figure:
    figure = Figure(figsize=(9.2, 4.6), layout="constrained")
    panel = figure.add_subplot(1, 1, 1)
    for field, delta in zip(fields, deltas, strict=True):
        name = str(field.calculation_metadata.get("model_name", field.model_id))
        panel.plot(
            field.time_utc.tolist(),
            delta,
            marker="o" if field.time_utc.size <= 48 else None,
            markersize=3,
            linewidth=1.4,
            label=name,
        )
    panel.axhline(0.0, color="#5f6b7a", linewidth=0.9, linestyle="--")
    panel.set_xlabel("UTC")
    panel.set_ylabel("Δρ = ρ − ρ_ref [kg m⁻³]")
    panel.set_title(
        f"{float(fields[0].latitude_deg.flat[0]):.4f}° latitude, "
        f"{float(fields[0].longitude_deg.flat[0]):.4f}° longitude, "
        f"{float(fields[0].altitude_km.flat[0]):g} km geometric altitude"
    )
    locator = AutoDateLocator()  # type: ignore[no-untyped-call]
    panel.xaxis.set_major_locator(locator)
    panel.xaxis.set_major_formatter(ConciseDateFormatter(locator))  # type: ignore[no-untyped-call]
    panel.grid(True, linestyle=":", linewidth=0.6, alpha=0.65)
    panel.legend()
    return figure


def _section(
    fields: Sequence[DensityField],
    deltas: Sequence[NDArray[np.float64]],
    *,
    axis: SectionAxis,
) -> Figure:
    reference = fields[0]
    times = cast(list[datetime], reference.time_utc[:, 0].tolist())
    coordinates = np.asarray(
        reference.latitude_deg[0, :] if axis == "latitude" else reference.longitude_deg[0, :]
    )
    stamps = mdates.date2num(_time_edges(times))  # type: ignore[no-untyped-call]
    edges = _coordinate_edges(axis, coordinates)
    limit = max(float(np.max(np.abs(delta))) for delta in deltas)
    limit = limit if limit > 0 else 1e-30
    norm = Normalize(-limit, limit)
    where = "longitude" if axis == "latitude" else "latitude"
    fixed = float(
        reference.longitude_deg[0, 0] if axis == "latitude" else reference.latitude_deg[0, 0]
    )
    heading = f"{times[0]:%Y-%m-%d %H:%M} → {times[-1]:%Y-%m-%d %H:%M} UTC"
    detail = f"{fixed:.4f}° {where}, {float(reference.altitude_km.flat[0]):g} km geometric altitude"
    figure = Figure(figsize=(7.6 * len(fields), 4.9), layout="constrained")
    figure.suptitle(
        f"{heading}   |   {detail}" if len(fields) > 1 else f"{heading}\n{detail}",
        fontsize=12,
    )
    panels: list[Axes] = []
    mesh = None
    colormap = colormaps[PERTURBATION_COLORMAP]
    for index, (field, delta) in enumerate(zip(fields, deltas, strict=True), start=1):
        panel = figure.add_subplot(1, len(fields), index)
        panels.append(panel)
        name = str(field.calculation_metadata.get("model_name", field.model_id))
        panel.set_title(f"{name} · Δρ {axis}–time section")
        mesh = panel.pcolormesh(stamps, edges, delta.T, cmap=colormap, norm=norm, shading="flat")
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
    bar.set_label("Δρ = ρ − ρ_ref [kg m⁻³]")
    return figure


def draw_perturbation_deltas(
    fields: Sequence[DensityField],
    deltas: Sequence[NDArray[np.float64]],
    *,
    axis: SectionAxis | None = None,
) -> Figure:
    """Draw precomputed Δρ arrays that belong to the given fields.

    The live path and a record restored from disk share this renderer: the
    caller proves the array matches the field's shape and coordinates, so the
    figure does not silently recompute a difference from another run.
    """
    if not fields or len(fields) != len(deltas):
        raise ValueError("Perturbation needs one delta per current result")
    for field, delta in zip(fields, deltas, strict=True):
        if np.asarray(delta).shape != field.request.shape:
            raise ValueError("Perturbation delta shape differs from the current result")
    if np.asarray(deltas[0]).ndim == 1:
        return _series(fields, deltas)
    if np.asarray(deltas[0]).ndim == 2:
        if axis not in ("latitude", "longitude"):
            raise ValueError("A section perturbation requires its section axis")
        return _section(fields, deltas, axis=axis)
    raise ValueError("Perturbation supports point series and UTC sections only")


def draw_perturbation(
    fields: Sequence[DensityField],
    references: Sequence[DensityField],
    *,
    axis: SectionAxis | None = None,
) -> Figure:
    """Draw Δρ for one model (series or section) or several models side by side."""
    if not fields or len(fields) != len(references):
        raise ValueError("Perturbation needs one quiet reference per current result")
    deltas = [
        _delta(current, reference) for current, reference in zip(fields, references, strict=True)
    ]
    return draw_perturbation_deltas(fields, deltas, axis=axis)
