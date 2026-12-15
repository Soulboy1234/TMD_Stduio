"""Global figures using offline Cartopy resources and a 300 dpi Agg writer."""

from __future__ import annotations

import logging
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING, Literal

import numpy as np

from thermodensity.compute.comparison import Difference
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.result import encode_json
from thermodensity.core.schemas import DensityField, FloatArray
from thermodensity.visualization.comparison_labels import formula_title, model_labels, named_formula

if sys.platform == "darwin":
    # Initialize Cartopy's PROJ binding on the main thread. When pyproj 3.7.2
    # first loads on a short-lived request thread, later forks (e.g. Git for
    # run provenance) can crash on macOS, even after that thread has exited.
    import pyproj  # noqa: F401

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure

Scale = Literal["log10", "linear"]
#: 二维地图投影。交互式球面不是这里的一种投影：它由 `globe.py` 的纹理加浏览器渲染。
Projection = Literal["plate_carree", "robinson"]
ColorLimits = tuple[float, float]
MAP_COLORMAP = "jet"
COASTLINE_WARNING = "Natural Earth 1:110m coastline unavailable. Graticule shown offline."
_plot_lock = Lock()
logger = logging.getLogger(__name__)


def _coastline() -> tuple[tuple[object, ...], tuple[str, ...]]:
    import cartopy
    from cartopy.io import shapereader

    relative = Path("shapefiles/natural_earth/physical/ne_110m_coastline.shp")
    diagnostics: list[str] = []
    for option in ("pre_existing_data_dir", "data_dir", "repo_data_dir"):
        path = Path(cartopy.config[option]) / relative
        if not all(path.with_suffix(suffix).is_file() for suffix in (".shp", ".shx", ".dbf")):
            continue
        reader = None
        try:
            reader = shapereader.Reader(path)
            return tuple(reader.geometries()), tuple(diagnostics)
        except Exception as error:
            diagnostic = (
                f"Natural Earth coastline unreadable at {path}: {type(error).__name__}: {error}"
            )
            diagnostics.append(diagnostic)
            logger.warning(diagnostic)
        finally:
            if reader is not None:
                reader.close()
    return (), (*diagnostics, COASTLINE_WARNING)


def _edges(axis: FloatArray, first: float, last: float) -> FloatArray:
    return np.concatenate(([first], (axis[:-1] + axis[1:]) / 2, [last]))


def nearest_grid_point(
    grid: GlobalGrid, latitude: float, longitude: float
) -> tuple[int, int] | None:
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None
    longitude_distance = np.abs((grid.longitude - longitude + 180) % 360 - 180)
    return int(np.argmin(np.abs(grid.latitude - latitude))), int(np.argmin(longitude_distance))


def validate_color_limits(limits: ColorLimits) -> ColorLimits:
    lower, upper = limits
    if not (np.isfinite(lower) and np.isfinite(upper) and lower < upper):
        raise ValueError("色标上下限必须为有限数值，且下限小于上限")
    return limits


def draw_map(
    request: GridRequest,
    fields: Sequence[DensityField],
    *,
    scale: Scale = "log10",
    projection: Projection = "plate_carree",
    difference: Difference | None = None,
    color_limits: ColorLimits | None = None,
    titles: Sequence[str] | None = None,
    heading: str | None = None,
) -> tuple[Figure, tuple[str, ...]]:
    """Build a standalone map for the console and PNG exports.

    ``titles`` and ``heading`` let a cross-group comparison keep each panel's
    own UTC and altitude in its title instead of claiming the first field's
    timestamp for the whole figure.
    """
    # Console startup also uses the map types and validators. Only load the
    # backends (and scan system fonts) when a figure is actually requested.
    import cartopy.crs as ccrs
    from matplotlib.colors import Normalize
    from matplotlib.figure import Figure

    if len(fields) not in (1, 2) or (difference is not None and len(fields) != 2):
        raise ValueError("A map requires one or two density fields or a two-model difference")
    if titles is not None and len(titles) != len(fields):
        raise ValueError("A map needs one title per displayed field")
    if projection not in ("plate_carree", "robinson") or scale not in (
        "log10",
        "linear",
    ):
        raise ValueError("Unsupported map projection or density scale")
    plates = ccrs.PlateCarree()
    map_crs = ccrs.Robinson() if projection == "robinson" else plates
    coastlines, warnings = _coastline()
    names = model_labels(fields)
    timestamp = request.time_utc.isoformat().replace("+00:00", "Z")

    if difference is not None:
        values = [difference.values]
        panel_titles = [formula_title(named_formula(difference.formula, names))]
        label = f"{difference.name.replace('_', ' ').capitalize()} [{difference.unit}]"
        finite = difference.values[np.isfinite(difference.values)]
        limit = float(np.max(np.abs(finite))) if finite.size else 0
        limit = limit or 1.0
        norm = Normalize(-limit, limit)
    else:
        values = [np.asarray(field.density_kg_m3) for field in fields]
        panel_titles = list(names)
        label = "Mass density [kg m⁻³]"
        if scale == "log10":
            values = [np.log10(data) for data in values]
            label = "log₁₀(ρ / kg m⁻³)"
        lower, upper = (
            min(float(data.min()) for data in values),
            max(float(data.max()) for data in values),
        )
        if lower == upper:
            padding = abs(lower) * 0.01 or 0.01
            lower, upper = lower - padding, upper + padding
        if color_limits is not None:
            lower, upper = validate_color_limits(color_limits)
        norm = Normalize(lower, upper)
    if titles is not None and difference is None:
        panel_titles = list(titles)

    figure = Figure(figsize=(7.6 * len(values), 4.9), layout="constrained")
    stamp = heading or f"{timestamp}   |   {request.altitude_km:g} km geometric altitude"
    figure.suptitle(stamp, fontsize=12)
    axes: list[Axes] = []
    longitudes = _edges(np.append(request.grid.longitude, 180), -180, 180)
    latitudes = _edges(request.grid.latitude, -90, 90)
    mesh = None
    for index, (data, title) in enumerate(zip(values, panel_titles, strict=True), start=1):
        axis = figure.add_subplot(1, len(values), index, projection=map_crs)
        axes.append(axis)
        axis.set_title(title)
        axis.set_global()
        # The first meridian's half-cells meet at the antimeridian.
        wrapped = np.concatenate((data, data[:, :1]), axis=1)
        mesh = axis.pcolormesh(
            longitudes,
            latitudes,
            wrapped,
            transform=plates,
            cmap=MAP_COLORMAP,
            norm=norm,
            shading="flat",
        )
        if coastlines:
            axis.add_geometries(
                coastlines, plates, facecolor="none", edgecolor="0.2", linewidth=0.5
            )
        grid = axis.gridlines(
            crs=plates,
            draw_labels=True,
            xlocs=np.arange(-120, 180, 60),
            ylocs=np.arange(-60, 90, 30),
            linewidth=0.45,
            color="0.25",
            alpha=0.55,
            linestyle=":",
            x_inline=False,
            y_inline=False,
        )
        grid.top_labels = False
        grid.right_labels = False
        grid.xlabel_style = {"size": 8}
        grid.ylabel_style = {"size": 8}
    assert mesh is not None
    bar = figure.colorbar(mesh, ax=axes, orientation="horizontal", shrink=0.78, pad=0.10)
    bar.set_label(label)
    annotations = [*warnings]
    if difference is not None:
        annotations.append(f"Masked points: {difference.masked_count:,}")
    if annotations:
        figure.supxlabel("  •  ".join(annotations), fontsize=8)
    return figure, warnings


def write_png(
    path: Path,
    request: GridRequest,
    fields: Sequence[DensityField],
    metadata: Mapping[str, object],
    *,
    scale: Scale = "log10",
    projection: Projection = "plate_carree",
    difference: Difference | None = None,
    color_limits: ColorLimits | None = None,
) -> tuple[str, ...]:
    with _plot_lock:
        from matplotlib.backends.backend_agg import FigureCanvasAgg

        figure, warnings = draw_map(
            request,
            fields,
            scale=scale,
            projection=projection,
            difference=difference,
            color_limits=color_limits,
        )
        FigureCanvasAgg(figure)
        figure.savefig(
            path,
            format="png",
            dpi=300,
            metadata={
                "Title": "ThermoDensity Studio",
                "Description": encode_json({**metadata, "colormap": MAP_COLORMAP}),
            },
        )
        figure.clear()
        return warnings
