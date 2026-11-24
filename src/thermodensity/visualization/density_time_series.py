"""Matplotlib figure for aligned fixed-location density time series."""

from collections.abc import Sequence
from typing import Literal

import numpy as np
from matplotlib.dates import AutoDateLocator, ConciseDateFormatter
from matplotlib.figure import Figure

from thermodensity.core.schemas import DensityField

TimeSeriesScale = Literal["log", "linear"]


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
