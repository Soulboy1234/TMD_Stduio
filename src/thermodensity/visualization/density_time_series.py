"""Matplotlib figures for fixed-location density time series."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, cast

import numpy as np
from matplotlib import colormaps
from matplotlib.axes import Axes
from matplotlib.dates import AutoDateLocator, ConciseDateFormatter
from matplotlib.figure import Figure
from numpy.typing import NDArray

from thermodensity.core.schemas import DensityField

TimeSeriesScale = Literal["log", "linear"]
#: Colors identify a model, line styles identify the retained result group.
CURVE_COLORS = "tab10"
CURVE_STYLES = ("-", "--", ":", "-.")


@dataclass(frozen=True)
class SeriesCurve:
    """One plotted curve; curves do not need to share a UTC axis."""

    label: str
    times: Sequence[datetime]
    values: NDArray[np.float64]
    group: int = 0
    color_index: int = 0


def _validate_aligned(fields: Sequence[DensityField]) -> None:
    if not fields:
        raise ValueError("At least one density time series is required")
    reference = fields[0]
    if len(reference.request.shape) != 1:
        raise ValueError("A density time series requires a one-dimensional request")
    for field in fields[1:]:
        if not (
            np.array_equal(field.time_utc, reference.time_utc)
            and np.array_equal(field.altitude_km, reference.altitude_km)
            and np.array_equal(field.latitude_deg, reference.latitude_deg)
            and np.array_equal(field.longitude_deg, reference.longitude_deg)
        ):
            raise ValueError("Time series must use the same UTC samples and location")


def draw_time_series(fields: Sequence[DensityField], *, scale: TimeSeriesScale = "log") -> Figure:
    _validate_aligned(fields)
    if scale not in ("log", "linear"):
        raise ValueError("Unsupported density time-series scale")
    reference = fields[0]
    figure = Figure(figsize=(9.2, 5.4), layout="constrained")
    axis = figure.add_subplot(1, 1, 1)
    for field in fields:
        name = str(field.calculation_metadata.get("model_name", field.model_id))
        axis.plot(
            field.time_utc.tolist(),
            np.asarray(field.density_kg_m3),
            marker="o" if field.time_utc.size <= 48 else None,
            markersize=3,
            linewidth=1.4,
            label=name,
        )
    axis.set_yscale(scale)
    axis.set_xlabel("UTC")
    axis.set_ylabel("Mass density [kg m⁻³]")
    axis.set_title(
        f"{float(reference.latitude_deg.flat[0]):.4f}° latitude, "
        f"{float(reference.longitude_deg.flat[0]):.4f}° longitude, "
        f"{float(reference.altitude_km.flat[0]):g} km geometric altitude"
    )
    locator = AutoDateLocator()  # type: ignore[no-untyped-call]
    axis.xaxis.set_major_locator(locator)
    axis.xaxis.set_major_formatter(ConciseDateFormatter(locator))  # type: ignore[no-untyped-call]
    axis.grid(True, which="both", linestyle=":", linewidth=0.6, alpha=0.65)
    axis.legend()
    return figure


def draw_series_comparison(
    curves: Sequence[SeriesCurve],
    *,
    scale: TimeSeriesScale = "log",
    title: str,
    ylabel: str = "Mass density [kg m⁻³]",
    zero_line: bool = False,
) -> Figure:
    """Overlay retained series results without resampling or filling gaps.

    Each curve keeps its own UTC samples; the shared axis is only a display
    scale, so a gap in one group never invents values for another. ``zero_line``
    marks the sign of a derived quantity such as a density perturbation.
    """
    if not curves:
        raise ValueError("At least one density time series is required")
    if scale not in ("log", "linear"):
        raise ValueError("Unsupported density time-series scale")
    figure = Figure(figsize=(9.6, 5.6), layout="constrained")
    axis: Axes = figure.add_subplot(1, 1, 1)
    palette = colormaps[CURVE_COLORS]
    for curve in curves:
        axis.plot(
            # Matplotlib converts datetimes through its date units; the stub
            # only advertises numeric sequences.
            cast("Any", list(curve.times)),
            np.asarray(curve.values),
            color=palette(curve.color_index % 10),
            linestyle=CURVE_STYLES[curve.group % len(CURVE_STYLES)],
            marker="o" if len(curve.times) <= 48 else None,
            markersize=2.8,
            linewidth=1.35,
            label=curve.label,
        )
    axis.set_yscale(scale)
    axis.set_xlabel("UTC")
    axis.set_ylabel(ylabel)
    axis.set_title(title)
    if zero_line:
        axis.axhline(0.0, color="#5f6b7a", linewidth=0.9, linestyle="--")
    locator = AutoDateLocator()  # type: ignore[no-untyped-call]
    axis.xaxis.set_major_locator(locator)
    axis.xaxis.set_major_formatter(ConciseDateFormatter(locator))  # type: ignore[no-untyped-call]
    axis.grid(True, which="both", linestyle=":", linewidth=0.6, alpha=0.65)
    axis.legend(
        fontsize=8,
        loc="upper center",
        bbox_to_anchor=(0.5, -0.14),
        ncol=min(len(curves), 3),
        frameon=False,
    )
    return figure


def draw_series_difference(
    curves: Sequence[SeriesCurve],
    *,
    unit: str,
    title: str,
    ylabel: str,
) -> Figure:
    """Per-model difference between two aligned series results.

    差值有正负，纵轴固定为线性；两组的 UTC 采样必须一致，调用方已核对，
    所以这里不会为任一条曲线插值或补齐。零基准线让符号方向一眼可读。
    """
    if not curves:
        raise ValueError("At least one aligned density time series is required")
    figure = Figure(figsize=(9.6, 5.0), layout="constrained")
    axis: Axes = figure.add_subplot(1, 1, 1)
    palette = colormaps[CURVE_COLORS]
    for curve in curves:
        axis.plot(
            cast("Any", list(curve.times)),
            np.asarray(curve.values),
            color=palette(curve.color_index % 10),
            linestyle=CURVE_STYLES[curve.group % len(CURVE_STYLES)],
            marker="o" if len(curve.times) <= 48 else None,
            markersize=2.8,
            linewidth=1.35,
            label=curve.label,
        )
    axis.axhline(0.0, color="#5f6b7a", linewidth=0.9, linestyle="--")
    axis.set_yscale("linear")
    axis.set_xlabel("UTC")
    axis.set_ylabel(ylabel)
    axis.set_title(title)
    locator = AutoDateLocator()  # type: ignore[no-untyped-call]
    axis.xaxis.set_major_locator(locator)
    axis.xaxis.set_major_formatter(ConciseDateFormatter(locator))  # type: ignore[no-untyped-call]
    axis.grid(True, which="both", linestyle=":", linewidth=0.6, alpha=0.65)
    axis.legend(fontsize=8, frameon=False)
    if unit == "%":
        axis.margins(y=0.12)
    return figure
