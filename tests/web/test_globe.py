"""The globe endpoint reuses the finished grid, its scale and its limits."""

import base64
from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from conftest import Console, grid_payload, wait_job

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _finished_grid(console: Console) -> dict:
    status, job = console.client.post("/api/simulation", grid_payload())
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    return finished


def test_globe_texture_for_a_single_model(console_factory: Callable[..., Console]) -> None:
    console = console_factory()
    _finished_grid(console)

    status, view = console.client.get("/api/globe?page=grid&view=0&scale=log10")
    assert status == 200, view
    assert (view["width"], view["height"]) == (2048, 1024)
    assert view["texture"].startswith("data:image/png;base64,")
    assert base64.b64decode(view["texture"].split(",", 1)[1]).startswith(PNG_SIGNATURE)
    assert view["model"] == "first"
    assert view["kind"] == "density"
    assert len(view["textures"]) == 1
    assert len(view["ticks"]) == 5
    assert len(view["colors"]) == 11
    assert view["label"].startswith("log")

    status, again = console.client.get("/api/globe?page=grid&view=0&scale=log10")
    assert again["texture"] == view["texture"]  # cached by run id


def test_globe_carries_its_coordinate_annotations(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    _finished_grid(console)

    status, body = console.client.get("/api/globe?page=grid&view=0")
    assert status == 200, body
    assert body["kind"] == "density"
    assert [item["model"] for item in body["textures"]] == ["first"]

    meridians = body["meridians"]
    assert [item["longitude"] for item in meridians] == [
        -150,
        -120,
        -90,
        -60,
        -30,
        0,
        30,
        60,
        90,
        120,
        150,
    ]
    assert [item["label"] for item in meridians[:2]] == ["150°W", "120°W"]
    assert meridians[5]["label"] == "0°"
    assert body["parallels"] == [-60, -30, 0, 30, 60]
    # 2025-01-01T12:00Z is the grid time; local mean solar time follows longitude.
    assert meridians[5]["time"] == "12:00"
    assert meridians[6]["time"] == "14:00"
    assert meridians[0]["time"] == "02:00"
    assert all(item["day_offset"] == 0 for item in meridians)
    assert "地方平太阳时" in body["local_time_note"]


def test_local_mean_solar_time_reports_the_day_offset() -> None:
    from thermodensity.web.render import local_mean_solar_time

    moment = datetime(2025, 1, 1, 2, 0, tzinfo=UTC)
    west = local_mean_solar_time(moment, -150)
    assert (west["time"], west["date"], west["day_offset"]) == ("16:00", "12-31", -1)
    assert west["utc_offset"] == "UTC-10:00"

    east = local_mean_solar_time(moment, 172.5)
    assert (east["time"], east["date"], east["day_offset"]) == ("13:30", "01-01", 0)
    assert east["utc_offset"] == "UTC+11:30"


def test_both_globes_need_two_results(console_factory: Callable[..., Console]) -> None:
    console = console_factory()
    status, job = console.client.post(
        "/api/simulation",
        grid_payload(models=[{"model": "first", "mode": "database", "options": {}}]),
    )
    assert status == 202, job
    assert wait_job(console.client, job["id"])["status"] == "completed"

    status, body = console.client.get("/api/globe?page=grid&view=both")
    assert status == 400
    assert "并列球面需要两个结果" in body["error"]

    # A single model therefore has no "both" option, and the default must not
    # pick it: the sphere falls back to that model.
    status, views = console.client.get("/api/results?page=grid")
    assert status == 200
    assert [view["key"] for view in views["views"]] == ["0"]
    status, body = console.client.get("/api/globe?page=grid")
    assert status == 200, body
    assert [item["model"] for item in body["textures"]] == ["first"]


def test_globe_honours_manual_limits(console_factory: Callable[..., Console]) -> None:
    console = console_factory()
    _finished_grid(console)

    status, body = console.client.get("/api/globe?page=grid&view=0&min=-13&max=-11")
    assert status == 200, body
    assert (body["vmin"], body["vmax"]) == (-13.0, -11.0)
    assert body["ticks"][0] == "-13.00"
    assert body["ticks"][-1] == "-11.00"


def test_globe_without_a_result_is_an_explicit_error(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()

    status, body = console.client.get("/api/globe?page=grid")

    assert status == 400
    assert "暂无球面视图" in body["error"]


def test_globe_assets_are_served_and_wired_into_the_page(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()

    status, content_type, script = console.client.get_raw("/static/globe3d.js")
    assert status == 200 and "javascript" in content_type
    assert "Globe3D" in script and "ViewGestures.bind" in script
    # Labels are projected into the DOM, so the graticule stays readable while it spins.
    assert "setAnnotations" in script
    assert "globe-label--meridian" in script
    assert "spherePoint" in script

    status, _, gestures = console.client.get_raw("/static/view-gestures.js")
    assert status == 200 and "pointerdown" in gestures and "gesturechange" in gestures

    status, mime, vendor = console.client.get_raw("/static/vendor/three.module.min.mjs")
    assert status == 200
    assert "javascript" in mime
    assert len(vendor) > 500_000 and "WebGLRenderer" in vendor
    assert sha256(vendor.encode()).hexdigest() == (
        "da09bac718fc60c80f72ee712c43bf7d7c497fdf84f505c46328f1b0c11d800d"
    )
    status, _, license_text = console.client.get_raw("/static/vendor/three.LICENSE")
    assert status == 200 and "2010-2023 three.js authors" in license_text

    status, _, page = console.client.get_raw("/")
    assert page.index("/static/view-gestures.js") < page.index("/static/app.js")
    # The globe is a view of the main display area, not a separate window.
    assert 'id="globe-view"' in page
    assert 'id="globe-canvas"' in page
    assert 'id="globe-canvas-1"' in page
    assert 'id="globe-legend-bar"' in page
    assert 'id="globe-reset"' in page
    assert 'id="globe-overlay"' not in page
    assert 'id="globe-open"' not in page
    assert '<option value="globe">' in page
    assert "orthographic" not in page
    # "并排显示两个球面" needs a second stage per panel, plus a label layer.
    assert page.count("data-globe-stage") - page.count("data-globe-stages") == 4
    assert page.count('class="globe-labels"') == 4
    assert 'id="comparison-globe-view"' in page
    # The comparison page can pick the sphere projection as well.
    comparison = page.split('id="page-comparison"', 1)[1]
    assert '<option value="globe">球面</option>' in comparison


def test_the_flat_map_and_export_reject_the_globe_projection(
    console_factory: Callable[..., Console], tmp_path: Path
) -> None:
    console = console_factory()
    _finished_grid(console)

    status, body = console.client.get("/api/map?page=grid&view=0&projection=globe")
    assert status == 400
    assert "Plate Carrée" in body["error"]

    status, body = console.client.post(
        "/api/export", {"directory": str(tmp_path / "exports"), "projection": "globe"}
    )
    assert status == 400
    assert "不支持导出" in body["error"]


def test_click_bounds_match_encoded_pixels(
    console_factory: Callable[..., Console], monkeypatch
) -> None:
    """Measure the map's actual transform during the final Agg draw, not a prior layout."""
    from io import BytesIO

    import pytest
    from cartopy.mpl.geoaxes import GeoAxes
    from PIL import Image

    from thermodensity.web import render

    console = console_factory()
    _finished_grid(console)
    original = render.draw_map
    drawn = []

    def track(*args, **kwargs):
        figure, warnings = original(*args, **kwargs)
        figure.set_dpi(72)

        def on_draw(event):
            drawn.append(
                [ax.transData.transform((65, -5)) for ax in figure.axes if isinstance(ax, GeoAxes)]
            )

        figure.canvas.mpl_connect("draw_event", on_draw)
        return figure, warnings

    monkeypatch.setattr(render, "draw_map", track)
    for view in ("0", "both", "diff:absolute"):
        status, data = console.client.get(f"/api/map?page=comparison&view={view}")
        assert status == 200
        png = base64.b64decode(data["image"].split(",")[1])
        assert Image.open(BytesIO(png)).size == (data["width"], data["height"])
        assert len(data["axes"]) == (2 if view == "both" else 1)
        for (px, py), axis in zip(drawn[-1], data["axes"], strict=True):
            x, y, w, h = axis["bbox"]
            assert (px - x) * 360 / w - 180 == pytest.approx(65, abs=0.01)
            assert (py - y) * 180 / h - 90 == pytest.approx(-5, abs=0.01)
