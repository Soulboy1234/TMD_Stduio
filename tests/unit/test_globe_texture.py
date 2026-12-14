"""The globe texture must be a seamless 2:1 raster with the field's own limits."""

import base64
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

import cartopy
import numpy as np
import pytest
import shapefile
from PIL import Image

from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.schemas import DensityField
from thermodensity.visualization.density_map import COASTLINE_WARNING
from thermodensity.visualization.globe import render_texture

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _request_and_field() -> tuple[GridRequest, DensityField]:
    request = GridRequest(
        "nrlmsis21",
        datetime(2026, 12, 4, tzinfo=UTC),
        400.0,
        GlobalGrid(5),
        driver_mode="manual",
    )
    longitude = np.deg2rad(request.grid.longitude)
    latitude = np.deg2rad(request.grid.latitude)[:, None]
    density = 1e-12 * (1.0 + 0.4 * np.cos(latitude) + 0.2 * np.cos(longitude)[None, :])
    field = DensityField(
        request=request.field_request(),
        model_version="test",
        density_kg_m3=density,
    )
    return request, field


@pytest.fixture
def coast_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # Exercise the real local reader independently of the developer's Cartopy cache.
    for key in ("data_dir", "pre_existing_data_dir", "repo_data_dir"):
        monkeypatch.setitem(cartopy.config, key, tmp_path)
    return tmp_path


def test_texture_is_two_to_one_and_has_no_margin(coast_root: Path) -> None:
    path = coast_root / "shapefiles/natural_earth/physical/ne_110m_coastline.shp"
    path.parent.mkdir(parents=True)
    with shapefile.Writer(str(path), shapeType=shapefile.POLYLINE) as writer:
        writer.field("source", "C")
        writer.line([[(10, 25), (30, 45)]])
        writer.record("Synthetic coastline")

    request, field = _request_and_field()

    texture = render_texture(request, field, width=256, height=128)

    assert texture.png.startswith(PNG_SIGNATURE)
    assert (texture.width, texture.height) == (256, 128)
    assert texture.vmin < texture.vmax
    assert texture.warnings == ()
    assert Image.open(BytesIO(texture.png)).size == (256, 128)


def test_missing_coastline_preserves_texture_and_reports_fallback(coast_root: Path) -> None:
    request, field = _request_and_field()
    texture = render_texture(request, field, width=256, height=128)
    assert texture.warnings == (COASTLINE_WARNING,)
    assert Image.open(BytesIO(texture.png)).size == (256, 128)


def test_texture_rejects_non_two_to_one_sizes() -> None:
    request, field = _request_and_field()

    with pytest.raises(ValueError, match="2:1"):
        render_texture(request, field, width=256, height=256)


def test_manual_limits_are_used_verbatim() -> None:
    request, field = _request_and_field()

    texture = render_texture(request, field, color_limits=(-13.0, -11.0))

    assert (texture.vmin, texture.vmax) == (-13.0, -11.0)


def test_longitude_seam_is_continuous() -> None:
    """A longitude-only field must not jump between the first and last columns."""
    request, field = _request_and_field()
    values = np.cos(np.deg2rad(request.grid.longitude))[None, :] * np.ones(
        (request.grid.latitude.size, 1)
    )
    field = DensityField(
        request=request.field_request(),
        model_version="test",
        density_kg_m3=1e-12 * (2.0 + values),
    )

    texture = render_texture(request, field, width=512, height=256)

    from matplotlib import image as mpimg

    pixels = mpimg.imread(BytesIO(texture.png), format="png")[..., :3]
    left = pixels[:, 0].mean()
    right = pixels[:, -1].mean()
    # Both edges sample the same 180th meridian; interpolation may differ by a
    # fraction of a pixel, but never by a whole cell.
    assert abs(float(left) - float(right)) < 0.02


def test_data_url_is_well_formed() -> None:
    request, field = _request_and_field()

    texture = render_texture(request, field, width=64, height=32)
    encoded = base64.b64encode(texture.png).decode("ascii")

    assert base64.b64decode(encoded).startswith(PNG_SIGNATURE)
