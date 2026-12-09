"""Offline ground track and analysis figures; display sampling never changes exports."""

from typing import Any

import cartopy.crs as ccrs
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from thermodensity.orbit.ground_track import ground_track
from thermodensity.visualization.density_map import _coastline, _plot_lock


def split_dateline(
    longitudes: Any, latitudes: Any
) -> tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]:
    track = ground_track(longitudes, latitudes)
    return track["longitude_deg"], track["latitude_deg"]


def draw_orbit(columns: dict[str, Any], path: Any, track: dict[str, Any] | None = None) -> None:
    with _plot_lock:
        figure = Figure(figsize=(11, 8), constrained_layout=True)
        FigureCanvasAgg(figure)
        axes = figure.add_subplot(211, projection=ccrs.PlateCarree())
        axes.set_global()
        axes.gridlines(draw_labels=True)
        coastlines, warnings = _coastline()
        if coastlines:
            axes.add_geometries(
                coastlines, ccrs.PlateCarree(), facecolor="none", edgecolor=".5", linewidth=0.5
            )
        lon, lat = (
            (track["longitude_deg"], track["latitude_deg"])
            if track is not None
            else split_dateline(columns["longitude_deg"], columns["latitude_deg"])
        )
        axes.plot(lon, lat, transform=ccrs.PlateCarree(), linewidth=0.7)
        axes.set_title("Ground track · WGS84 / ITRS" + (" · offline graticule" if warnings else ""))
        analysis = figure.add_subplot(212)
        analysis.plot(
            np.asarray(columns["elapsed_s"]) / 86400,
            np.asarray(columns["altitude_m"]) / 1000,
            label="Ellipsoid altitude",
        )
        analysis.set_xlabel("SI days since initial UTC")
        analysis.set_ylabel("Altitude (km)")
        analysis.grid(True, alpha=0.3)
        figure.savefig(path, dpi=180)
        figure.clear()
