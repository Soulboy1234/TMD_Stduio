"""Flat map projections stay in the matplotlib pipeline; the globe is not one of them."""

from datetime import UTC, datetime

import cartopy.crs as ccrs
import numpy as np
import pytest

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


def test_flat_projections_keep_their_cartopy_crs() -> None:
    request, field = _request_and_field()

    plate, _ = draw_map(request, [field], projection="plate_carree")
    robinson, _ = draw_map(request, [field], projection="robinson")

    assert isinstance(plate.axes[0].projection, ccrs.PlateCarree)
    assert isinstance(robinson.axes[0].projection, ccrs.Robinson)


def test_both_flat_projections_share_one_color_scale() -> None:
    request, field = _request_and_field()

    plate, _ = draw_map(request, [field], projection="plate_carree")
    robinson, _ = draw_map(request, [field], projection="robinson")

    plate_norm = plate.axes[0].collections[0].norm
    robinson_norm = robinson.axes[0].collections[0].norm
    assert (robinson_norm.vmin, robinson_norm.vmax) == (plate_norm.vmin, plate_norm.vmax)


def test_the_globe_is_not_a_matplotlib_projection() -> None:
    request, field = _request_and_field()

    # The interactive globe is a texture plus WebGL, so the PNG pipeline rejects it.
    with pytest.raises(ValueError, match="Unsupported map projection"):
        draw_map(request, [field], projection="globe")  # type: ignore[arg-type]


def test_unknown_projection_is_rejected() -> None:
    request, field = _request_and_field()

    with pytest.raises(ValueError, match="Unsupported map projection"):
        draw_map(request, [field], projection="mercator")  # type: ignore[arg-type]
