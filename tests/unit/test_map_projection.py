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


def test_bad_coastline_retains_diagnostic_and_uses_requested_colors(tmp_path, monkeypatch):
    import cartopy
    from cartopy.io import shapereader

    def broken(path):
        raise OSError("synthetic damaged coastline")

    for key in ("pre_existing_data_dir", "repo_data_dir", "data_dir"):
        monkeypatch.setitem(cartopy.config, key, tmp_path / key)
    base = tmp_path / "data_dir/shapefiles/natural_earth/physical"
    base.mkdir(parents=True)
    for suffix in ("shp", "shx", "dbf"):
        (base / f"ne_110m_coastline.{suffix}").touch()
    monkeypatch.setattr(shapereader, "Reader", broken)
    request, field = _request_and_field()
    figure, warnings = draw_map(request, [field], color_limits=(-13, -11))
    assert any("synthetic damaged" in warning for warning in warnings)
    assert figure.axes[0].collections[0].get_clim() == (-13, -11)


def test_invalid_panels_and_constant_sphere_range():
    from dataclasses import replace

    from thermodensity.visualization.globe import render_texture
    from thermodensity.web.render import globe_compare_view

    request, field = _request_and_field()
    with pytest.raises(ValueError, match="one or two"):
        draw_map(request, [])
    with pytest.raises(ValueError, match="title"):
        draw_map(request, [field], titles=[])
    with pytest.raises(ValueError, match="scale"):
        render_texture(request, field, scale="sqrt")
    constant = replace(field, density_kg_m3=np.full(field.request.shape, 1e-12))
    texture = render_texture(request, constant, width=128, height=64)
    assert texture.vmin < -12 < texture.vmax
    for limits in (None, (-14, -10)):
        result = globe_compare_view(request, [constant, constant], scale="log10", limits=limits)
        assert result["vmin"] < -12 < result["vmax"]
        if limits:
            assert (result["vmin"], result["vmax"]) == limits


def test_ground_track_plot_breaks_at_dateline():
    from thermodensity.visualization.orbit import split_dateline

    longitude, latitude = split_dateline([179, -179], [1, 2])
    np.testing.assert_array_equal(longitude, [179, np.nan, -179])
    np.testing.assert_array_equal(latitude, [1, np.nan, 2])
