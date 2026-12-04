"""The orthographic globe rides on the existing map pipeline, not a parallel one."""

from datetime import UTC, datetime

import cartopy.crs as ccrs
import numpy as np
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg

from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.schemas import DensityField
from thermodensity.visualization.density_map import draw_map


def _request_and_field() -> tuple[GridRequest, DensityField]:
    request = GridRequest(
        "nrlmsis21",
        datetime(2026, 11, 1, tzinfo=UTC),
        400.0,
        GlobalGrid(5),
        driver_mode="manual",
    )
    latitude = np.deg2rad(request.grid.latitude)[:, None]
    density = 1e-12 * (1.0 + 0.5 * np.cos(latitude)) * np.ones((1, request.grid.longitude.size))
    field = DensityField(
        request=request.field_request(),
        model_version="test",
        density_kg_m3=density,
    )
    return request, field


def test_orthographic_projection_draws_a_globe_with_empty_corners() -> None:
    request, field = _request_and_field()

    figure, _ = draw_map(request, [field], projection="orthographic")

    axis = figure.axes[0]
    assert isinstance(axis.projection, ccrs.Orthographic)
    assert axis.projection.proj4_params["lon_0"] == 0.0

    canvas = FigureCanvasAgg(figure)
    canvas.draw()
    pixels = np.asarray(canvas.buffer_rgba())
    colored = pixels[..., :3].min(axis=2) < 245
    # A globe covers a circle, not the rectangle: corners stay blank.
    assert not colored[0, 0]
    assert not colored[-1, -1]
    assert colored.mean() > 0.15


def test_orthographic_matches_the_plate_carree_color_scale() -> None:
    request, field = _request_and_field()

    globe, _ = draw_map(request, [field], projection="orthographic")
    plate, _ = draw_map(request, [field], projection="plate_carree")

    globe_norm = globe.axes[0].collections[0].norm
    plate_norm = plate.axes[0].collections[0].norm
    assert (globe_norm.vmin, globe_norm.vmax) == (plate_norm.vmin, plate_norm.vmax)


def test_unknown_projection_is_rejected() -> None:
    request, field = _request_and_field()

    with pytest.raises(ValueError, match="Unsupported map projection"):
        draw_map(request, [field], projection="mercator")  # type: ignore[arg-type]
