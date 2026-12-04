"""The globe endpoint reuses the finished grid, its scale and its limits."""

import base64
from collections.abc import Callable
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
    assert view["substituted"] is False
    assert len(view["ticks"]) == 5
    assert len(view["colors"]) == 11
    assert view["label"].startswith("log")

    status, again = console.client.get("/api/globe?page=grid&view=0&scale=log10")
    assert again["texture"] == view["texture"]  # cached by run id


def test_globe_marks_both_and_difference_views_as_substituted(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    _finished_grid(console)

    for view in ("both", "diff:absolute"):
        status, body = console.client.get(f"/api/globe?page=grid&view={view}")
        assert status == 200, body
        assert body["substituted"] is True
        assert body["model"] == "first"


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
    assert "Globe3D" in script and "pointerdown" in script

    status, _, vendor = console.client.get_raw("/static/vendor/three.min.js")
    assert status == 200
    assert len(vendor) > 500_000 and "WebGLRenderer" in vendor

    status, _, page = console.client.get_raw("/")
    # The globe is a view of the main display area, not a separate window.
    assert 'id="globe-view"' in page
    assert 'id="globe-canvas"' in page
    assert 'id="globe-legend-bar"' in page
    assert 'id="globe-reset"' in page
    assert 'id="globe-overlay"' not in page
    assert 'id="globe-open"' not in page
    assert '<option value="globe">' in page
    assert "orthographic" not in page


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
