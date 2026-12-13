"""Equirectangular textures for the interactive globe view.

The console's 3D view is not a second renderer: it takes the same field,
colour limits, coastline and graticule as the flat map and bakes them into
one 2:1 texture, which the browser wraps around a sphere. Keeping the
rasterisation here means the globe and the PNG cannot drift apart.

Coordinate labels are not baked in: the browser projects them onto the
sphere at draw time, so they stay sharp while rotating and can carry the
local mean solar time of each labelled meridian.
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import cast

import cartopy.crs as ccrs
import numpy as np
from cartopy.mpl.geoaxes import GeoAxes
from matplotlib import colormaps
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import Normalize
from matplotlib.figure import Figure
from numpy.typing import NDArray

from thermodensity.compute.comparison import Difference
from thermodensity.core.grid import GridRequest
from thermodensity.core.schemas import DensityField
from thermodensity.visualization.density_map import (
    MAP_COLORMAP,
    ColorLimits,
    Scale,
    _coastline,
    validate_color_limits,
)

TEXTURE_WIDTH = 2048
TEXTURE_HEIGHT = 1024
TEXTURE_DPI = 100
GRATICULE_STEP_DEG = 30.0
#: Rendering a difference leaves masked points readable instead of black.
MASKED_COLOR = "#d8dee6"

__all__ = [
    "GlobeTexture",
    "TEXTURE_HEIGHT",
    "TEXTURE_WIDTH",
    "render_difference_texture",
    "render_texture",
]


@dataclass(frozen=True)
class GlobeTexture:
    """One 2:1 PNG plus the colour range it was rendered with."""

    png: bytes
    width: int
    height: int
    vmin: float
    vmax: float
    warnings: tuple[str, ...]


def _limits(values: NDArray[np.float64], color_limits: ColorLimits | None) -> tuple[float, float]:
    lower = float(np.min(values))
    upper = float(np.max(values))
    if not upper > lower:
        padding = abs(lower) * 0.01 or 0.01
        lower, upper = lower - padding, upper + padding
    if color_limits is not None:
        lower, upper = validate_color_limits(color_limits)
    return lower, upper


def _resample(
    values: NDArray[np.float64],
    latitude: NDArray[np.float64],
    longitude: NDArray[np.float64],
    height: int,
    width: int,
) -> NDArray[np.float64]:
    """Bilinear resample onto the texture grid, wrapping in longitude.

    Drawing the source grid cell by cell leaves hairline seams between
    latitude rows; resampling first lets the whole texture go down as one
    image with no cell boundaries at all.
    """
    out_latitude = 90.0 - (np.arange(height) + 0.5) * (180.0 / height)
    out_longitude = -180.0 + (np.arange(width) + 0.5) * (360.0 / width)

    step_longitude = float(longitude[1] - longitude[0])
    across = (out_longitude - float(longitude[0])) / step_longitude
    across_floor = np.floor(across)
    weight_longitude = across - across_floor
    left = np.mod(across_floor.astype(np.intp), longitude.size)
    right = np.mod(left + 1, longitude.size)
    rows = values[:, left] * (1.0 - weight_longitude) + values[:, right] * weight_longitude

    step_latitude = float(latitude[1] - latitude[0])
    down = np.clip((out_latitude - float(latitude[0])) / step_latitude, 0.0, latitude.size - 1.0)
    down_floor = np.floor(down)
    weight_latitude = down - down_floor
    upper = down_floor.astype(np.intp)
    lower = np.minimum(upper + 1, latitude.size - 1)
    sampled = (
        rows[upper] * (1.0 - weight_latitude)[:, None] + rows[lower] * weight_latitude[:, None]
    )
    return np.asarray(sampled, dtype=np.float64)


def _bake(
    request: GridRequest,
    values: NDArray[np.float64],
    *,
    vmin: float,
    vmax: float,
    width: int,
    height: int,
) -> GlobeTexture:
    if width < 2 or height < 2 or width != 2 * height:
        raise ValueError("A globe texture must be 2:1")
    coastlines, warnings = _coastline()
    plates = ccrs.PlateCarree()
    sampled = _resample(values, request.grid.latitude, request.grid.longitude, height, width)
    colormap = colormaps[MAP_COLORMAP].with_extremes(bad=MASKED_COLOR)

    figure = Figure(figsize=(width / TEXTURE_DPI, height / TEXTURE_DPI), dpi=TEXTURE_DPI)
    figure.patch.set_facecolor("black")
    axis = cast(GeoAxes, figure.add_axes((0.0, 0.0, 1.0, 1.0), projection=plates))
    axis.set_global()
    axis.set_axis_off()
    axis.imshow(
        sampled,
        origin="upper",
        extent=(-180.0, 180.0, -90.0, 90.0),
        transform=plates,
        cmap=colormap,
        norm=Normalize(vmin, vmax),
        interpolation="nearest",
    )
    if coastlines:
        axis.add_geometries(coastlines, plates, facecolor="none", edgecolor="0.12", linewidth=1.0)
    # The texture only carries the graticule curvature; labels are projected
    # by the browser into a crisp overlay.
    axis.gridlines(
        crs=plates,
        xlocs=np.arange(-150, 180, GRATICULE_STEP_DEG),
        ylocs=np.arange(-60, 90, GRATICULE_STEP_DEG),
        linewidth=0.8,
        color="0.15",
        alpha=0.38,
        linestyle=":",
    )

    buffer = BytesIO()
    FigureCanvasAgg(figure)
    figure.savefig(buffer, format="png", dpi=TEXTURE_DPI, facecolor="black", edgecolor="none")
    return GlobeTexture(
        png=buffer.getvalue(),
        width=width,
        height=height,
        vmin=vmin,
        vmax=vmax,
        warnings=warnings,
    )


def render_texture(
    request: GridRequest,
    field: DensityField,
    *,
    scale: Scale = "log10",
    color_limits: ColorLimits | None = None,
    width: int = TEXTURE_WIDTH,
    height: int = TEXTURE_HEIGHT,
) -> GlobeTexture:
    """Bake one global field into an equirectangular PNG.

    The image is exactly 2:1, has no axes or margins, and its first row is
    90°N with the first column at 180°W — the convention the globe shader
    samples by longitude and latitude.
    """
    if scale not in ("log10", "linear"):
        raise ValueError("Unsupported density scale")
    values = np.asarray(field.density_kg_m3, dtype=np.float64)
    if scale == "log10":
        values = np.log10(values)
    lower, upper = _limits(values, color_limits)
    return _bake(request, values, vmin=lower, vmax=upper, width=width, height=height)


def render_difference_texture(
    request: GridRequest,
    difference: Difference,
    *,
    width: int = TEXTURE_WIDTH,
    height: int = TEXTURE_HEIGHT,
) -> GlobeTexture:
    """Bake a two-model difference with a symmetric, zero-centred range."""
    values = np.asarray(difference.values, dtype=np.float64)
    finite = values[np.isfinite(values)]
    limit = float(np.max(np.abs(finite))) if finite.size else 0.0
    limit = limit or 1.0
    return _bake(request, values, vmin=-limit, vmax=limit, width=width, height=height)
