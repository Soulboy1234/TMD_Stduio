"""HTTP-level coverage of the local console workflows."""

import base64
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import httpx
import pytest
from conftest import (
    TIME,
    Console,
    ExampleAdapter,
    grid_payload,
    mock_http,
    perturbation_source,
    upload_flux,
    wait_job,
)

from thermodensity import __version__
from thermodensity.core.config import AppSettings
from thermodensity.core.schemas import DriverInterpolation, DriverMode
from thermodensity.data.types import TimeWindow, parse_utc
from thermodensity.web.state import MODE_HELP, MODEL_MODE_NOTES, MODEL_OPTION_HELP

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def image_bytes(payload: dict[str, Any]) -> bytes:
    return base64.b64decode(payload["image"].split(",", 1)[1])


def test_index_bootstrap_and_static_assets(console_factory: Callable[..., Console]) -> None:
    console = console_factory()
    status, content_type, body = console.client.get_raw("/")
    assert status == 200
    assert content_type == "text/html"
    assert "ThermoDensity Studio" in body
    assert "/static/app.js" in body
    assert "/static/context-help.js" in body
    assert console.client.get_raw("/static/context-help.js")[0] == 200

    before = datetime.now(UTC).date()
    status, bootstrap = console.client.get("/api/bootstrap")
    after = datetime.now(UTC).date()
    assert status == 200
    defaults = bootstrap["defaults"]
    day = defaults["time"][:10]
    assert day in {before.isoformat(), after.isoformat()}
    assert defaults["time"] == f"{day}T00:00:00Z"
    assert defaults["series_end"] == f"{day}T23:00:00Z"
    assert defaults["series_step_hours"] == 1
    assert bootstrap["version"] == __version__
    assert bootstrap["data_root"] == str(console.state.settings.data_root)
    assert [model["id"] for model in bootstrap["models"]][:2] == ["first", "second"]
    assert bootstrap["defaults"]["resolution_deg"] == 2
    assert set(bootstrap["mode_help"]) == {"automatic", "database", "manual"}
    assert all(text for text in bootstrap["mode_help"].values())
    assert all("mode_notes" in model for model in bootstrap["models"])
    assert {field["name"] for field in bootstrap["fields"]} >= {"Dst", "AE", "Kp"}

    status, body = console.client.get("/api/missing")
    assert status == 404 and "不存在" in body["error"]
    status, body = console.client.get("/api/bootstrap", headers={"Host": "evil.example"})
    assert status == 403
    for origin in (console.client.base, console.client.base.replace("127.0.0.1", "localhost")):
        assert console.client.get("/api/bootstrap", headers={"Origin": origin})[0] == 200
        assert console.client.get("/api/bootstrap", headers={"Origin": origin + "0"})[0] == 403
    status, body = console.client.get("/static/%2e%2e/state.py")
    assert status == 404


def test_disabled_model_keeps_history_but_cannot_recompute_reference(console_factory):
    console = console_factory()
    run_and_retain(
        console,
        grid_payload(output="time_series", series={"end": "2025-01-01T13:00:00Z", "step_hours": 1}),
    )
    console.state.preferences.set_enabled("models", "first", False)
    binding = perturbation_source(console.client, "first")
    data = {**binding, "model": "first", "reference": {"flux": 1}}
    code, error = console.client.post("/api/perturbation", data)
    assert code == 400 and "启用" in error["error"]
    assert perturbation_source(console.client, "first") == binding
    console.state.preferences.set_enabled("models", "first", True)
    code, job = console.client.post("/api/perturbation", data)
    assert code == 202 and wait_job(console.client, job["id"])["status"] == "completed"


def test_console_includes_offline_symbols(console_factory: Callable[..., Console]) -> None:
    client = console_factory().client
    _, _, html = client.get_raw("/")
    pages = set(re.findall(r'data-page="([^"]+)"', html))
    icons = set(re.findall(r'href="/static/icons.svg#([^"]+)"', html))
    assert pages and icons
    for filename in ("studio.svg", "atmosphere.svg", "icons.svg"):
        status, mime, source = client.get_raw(f"/static/{filename}")
        assert status == 200 and mime == "image/svg+xml"
        svg = ElementTree.fromstring(source)
        assert svg.tag == "{http://www.w3.org/2000/svg}svg"
        if filename == "icons.svg":
            assert pages | icons <= {node.get("id") for node in svg.findall("{*}symbol")}


def test_grid_run_map_sample_and_comparison(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    status, job = console.client.post("/api/simulation", grid_payload())
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished

    result = finished["result"]
    assert result["kind"] == "grid"
    assert [field["shape"] for field in result["fields"]] == [[37, 72], [37, 72]]
    assert [record["driver_mode"] for record in result["records"]] == ["database", "automatic"]
    assert result["records"][0]["request"]["synchronize"] is False
    resolver = console.state.workspace.simulation.models.resolver
    assert resolver.modes == [DriverMode.DATABASE, DriverMode.AUTOMATIC]  # type: ignore[attr-defined]

    status, view = console.client.get("/api/map?page=grid&view=both")
    assert status == 200
    assert [axis["title"] for axis in view["axes"]] == ["first", "second"]
    assert view["pick"] is True
    assert image_bytes(view).startswith(PNG_SIGNATURE)
    assert "每个模型 2,664 点" in "\n".join(view["diagnostics"])

    status, sample = console.client.post("/api/sample", {"latitude": -15, "longitude": 60})
    assert status == 200
    assert sample["row"] == 15 and sample["column"] == 48
    expected = float(console.state.grid.fields[0].density_kg_m3[15, 48])  # type: ignore[union-attr]
    assert sample["rows"][0][1] == f"{expected:.12e}"
    assert len(sample["rows"]) == 2
    # The simulation table keeps its three columns; deviation columns are
    # added only when the comparison page asks for them.
    assert all(len(row) == 3 for row in sample["rows"])

    status, single = console.client.get("/api/map?page=grid&view=1")
    assert [axis["title"] for axis in single["axes"]] == ["second"]

    status, comparison = console.client.get("/api/results?page=comparison")
    assert status == 200
    assert [item["key"] for item in comparison["views"]][0] == "both"
    assert len([item for item in comparison["views"] if item["key"].startswith("diff:")]) == 3

    for key, expression in (
        ("absolute", "first − second"),
        ("relative", "100 × (first − second) / second"),
        ("log10", "log10(first / second)"),
    ):
        status, difference = console.client.get(f"/api/map?page=comparison&view=diff:{key}")
        assert status == 200
        assert difference["axes"][0]["title"] == expression
        assert expression in difference["diagnostics"][0]
        assert "屏蔽 0 点" in "\n".join(difference["diagnostics"])
        assert image_bytes(difference).startswith(PNG_SIGNATURE)

    status, body = console.client.get("/api/map?page=grid&view=0&min=1&max=0")
    assert status == 400 and "色标" in body["error"]


def test_simulation_accepts_more_than_two_models(
    console_factory: Callable[..., Console], tmp_path: Path
) -> None:
    """Model selection is not capped at two; views and export cover every selected model."""
    console = console_factory(
        adapters=(ExampleAdapter("first"), ExampleAdapter("second"), ExampleAdapter("third"))
    )
    payload = grid_payload(
        models=[
            {"model": "first", "mode": "database", "options": {}},
            {"model": "second", "mode": "automatic", "options": {}},
            {"model": "third", "mode": "automatic", "options": {}},
        ]
    )
    status, job = console.client.post("/api/simulation", payload)
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    result = finished["result"]
    assert [field["model_id"] for field in result["fields"]] == ["first", "second", "third"]
    assert [view["key"] for view in result["views"]] == ["0", "1", "2"]

    status, view = console.client.get("/api/map?page=grid&view=2")
    assert status == 200 and [axis["title"] for axis in view["axes"]] == ["third"]

    status, job = console.client.post("/api/export", {"directory": "exports"})
    assert status == 202, job
    exported = wait_job(console.client, job["id"])
    assert exported["status"] == "completed", exported
    bundle = Path(exported["result"]["path"])
    assert exported["result"]["count"] == 12
    assert len(list(bundle.iterdir())) == 13
    assert (bundle / "summary.json").is_file()
    assert (bundle / "first.nc").is_file() and (bundle / "third.nc").is_file()
    assert not (bundle / "comparison.nc").exists()

    status, body = console.client.post("/api/simulation", {**grid_payload(), "models": []})
    assert status == 400 and "至少一个模型" in body["error"]

    series = grid_payload(
        models=[
            {"model": "first", "mode": "database", "options": {}},
            {"model": "second", "mode": "automatic", "options": {}},
            {"model": "third", "mode": "automatic", "options": {}},
        ],
        output="time_series",
        series={
            "end": "2025-01-01T14:00:00Z",
            "step_hours": 1,
            "latitude": 10,
            "longitude": 20,
        },
    )
    status, job = console.client.post("/api/simulation", series)
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    assert [field["model_id"] for field in finished["result"]["fields"]] == [
        "first",
        "second",
        "third",
    ]
    status, view = console.client.get("/api/series?scale=log")
    assert status == 200 and image_bytes(view).startswith(PNG_SIGNATURE)


def test_time_series_runs_and_renders(console_factory: Callable[..., Console]) -> None:
    console = console_factory()
    payload = grid_payload(
        models=[{"model": "first", "mode": "database", "options": {}}],
        output="time_series",
        series={
            "end": "2025-01-01T15:00:00Z",
            "step_hours": 1,
            "latitude": 31.2304,
            "longitude": 121.4737,
        },
    )
    status, job = console.client.post("/api/simulation", payload)
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    assert finished["result"]["kind"] == "series"
    assert finished["result"]["fields"][0]["shape"] == [4]
    request = finished["result"]["records"][0]["request"]
    assert request["time_utc"]["count"] == 4
    assert request["time_utc"]["first"].startswith("2025-01-01T12:00")
    assert request["time_utc"]["last"].startswith("2025-01-01T15:00")

    status, view = console.client.get("/api/series?scale=log")
    assert status == 200
    assert image_bytes(view).startswith(PNG_SIGNATURE)
    assert "4 个 UTC 采样点" in "\n".join(view["diagnostics"])

    status, results = console.client.get("/api/results?page=simulation")
    assert results["kind"] == "series"


@pytest.mark.parametrize(
    ("output", "key", "label", "limit"),
    [
        ("time_series", "latitude", "纬度", 90),
        ("time_series", "longitude", "经度", 180),
        ("latitude_time", "fixed", "固定经度", 180),
        ("longitude_time", "fixed", "固定纬度", 90),
    ],
)
def test_invalid_coordinates_never_start_jobs_or_manual_preview(
    console_factory: Callable[..., Console], output: str, key: str, label: str, limit: int
) -> None:
    console = console_factory()
    payload = grid_payload(output=output)
    params = {"end": "2025-01-01T13:00:00Z", "step_hours": 1}
    payload["series" if output == "time_series" else "section"] = params
    if key == "fixed":
        status, body = console.client.post("/api/simulation", payload)
        assert status == 400 and label in body["error"]
    for value in (
        False,
        True,
        None,
        "",
        " ",
        "35e",
        "3_5",
        "NaN",
        "inf",
        -limit - 1,
        limit + 1,
        10**400,
    ):
        params[key] = value
        status, body = console.client.post("/api/simulation", payload)
        assert status == 400 and label in body["error"], (value, status, body)
    params[key] = "35e"
    payload.update(
        models=[{"model": "first", "mode": "manual"}],
        manual_files=[upload_flux(console.client, [TIME])],
    )
    for endpoint in ("/api/manual/preview", "/api/simulation"):
        status, body = console.client.post(endpoint, payload)
        assert status == 400 and label in body["error"]
    assert not list((console.state.settings.data_root / "raw" / "manual").glob("*.csv"))
    assert console.state.job_view() is None
    assert console.client.get("/api/history")[1]["runs"] == []


def test_series_coordinates_round_trip_with_optional_defaults(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    for coordinates in (
        {},
        {"longitude": -75},
        {"latitude": 35},
        {"latitude": 0, "longitude": -180},
        {"latitude": -90, "longitude": 0},
        {"latitude": 90, "longitude": 180},
        {"latitude": "31.230456", "longitude": -121.473712},
    ):
        payload = grid_payload(
            models=[{"model": "first", "mode": "database"}],
            output="time_series",
            series={"end": "2025-01-01T13:00:00Z", **coordinates},
        )
        status, job = console.client.post("/api/simulation", payload)
        assert status == 202, job
        finished = wait_job(console.client, job["id"])
        assert finished["status"] == "completed", finished
        run_id = finished["result"]["fields"][0]["run_id"]
        status, saved = console.client.post("/api/history/details", {"run_ids": [run_id]})
        assert status == 200
        request = saved["details"][0]["request"]
        for key in ("latitude", "longitude"):
            assert request[key + "_deg"] == [float(coordinates.get(key, 0))] * 2


@pytest.mark.parametrize("output", ["latitude_time", "longitude_time"])
def test_section_accepts_explicit_zero_coordinate(
    console_factory: Callable[..., Console], output: str
) -> None:
    console = console_factory()
    payload = grid_payload(
        models=[{"model": "first", "mode": "database"}],
        output=output,
        section={"end": "2025-01-01T13:00:00Z", "fixed": 0, "resolution_deg": 5},
    )
    status, job = console.client.post("/api/simulation", payload)
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    assert finished["result"]["fixed"] == 0


def test_map_sampling_requires_explicit_coordinates(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    run_and_retain(console, grid_payload())
    for page in ("grid", "comparison"):
        payload = {"page": page, "latitude": 0, "longitude": 0}
        for key, label in (("latitude", "纬度"), ("longitude", "经度")):
            for value in (None, "", False, "120e", "NaN", -181):
                status, body = console.client.post("/api/sample", {**payload, key: value})
                assert status == 400 and label in body["error"]
            status, body = console.client.post(
                "/api/sample", {k: v for k, v in payload.items() if k != key}
            )
            assert status == 400 and label in body["error"]
        status, body = console.client.post("/api/sample", payload)
        assert status == 200 and (body["row"], body["column"]) == (18, 36)


def test_section_views_run_and_render(console_factory: Callable[..., Console]) -> None:
    console = console_factory()
    payload = grid_payload(
        output="latitude_time",
        section={
            "end": "2025-01-01T15:00:00Z",
            "step_hours": 1,
            "fixed": 121.4737,
            "resolution_deg": 5,
        },
    )
    status, job = console.client.post("/api/simulation", payload)
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    result = finished["result"]
    assert result["kind"] == "section"
    assert result["axis"] == "latitude"
    assert result["fixed"] == pytest.approx(121.4737)
    assert result["resolution_deg"] == 5
    assert [field["shape"] for field in result["fields"]] == [[4, 37], [4, 37]]

    status, view = console.client.get("/api/section?scale=log10")
    assert status == 200, view
    assert image_bytes(view).startswith(PNG_SIGNATURE)
    diagnostics = "\n".join(view["diagnostics"])
    assert "4 个 UTC 采样点" in diagnostics
    assert "37 个纬度格点" in diagnostics
    status, linear = console.client.get("/api/section?scale=linear")
    assert status == 200 and image_bytes(linear).startswith(PNG_SIGNATURE)
    status, body = console.client.get("/api/section?scale=bad")
    assert status == 400 and "色标" in body["error"]

    status, results = console.client.get("/api/results?page=simulation")
    assert results["kind"] == "section" and results["axis"] == "latitude"
    status, results = console.client.get("/api/results?page=section")
    assert results["kind"] == "section"

    payload = grid_payload(
        models=[{"model": "first", "mode": "database", "options": {}}],
        output="longitude_time",
        section={
            "end": "2025-01-01T15:00:00Z",
            "step_hours": 1,
            "fixed": 31.2304,
            "resolution_deg": 5,
        },
    )
    status, job = console.client.post("/api/simulation", payload)
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    assert finished["result"]["axis"] == "longitude"
    assert [field["shape"] for field in finished["result"]["fields"]] == [[4, 72]]
    status, view = console.client.get("/api/section?scale=log10")
    assert status == 200
    assert "72 个经度格点" in "\n".join(view["diagnostics"])

    invalid = grid_payload(
        output="latitude_time",
        section={
            "end": "2025-01-01T15:00:00Z",
            "step_hours": 1,
            "fixed": 200,
            "resolution_deg": 5,
        },
    )
    status, body = console.client.post("/api/simulation", invalid)
    assert status == 400 and "固定经度" in body["error"]
    invalid["section"] = {
        "end": "2025-01-01T15:00:00Z",
        "step_hours": 1,
        "fixed": 0,
        "resolution_deg": 3,
    }
    status, body = console.client.post("/api/simulation", invalid)
    assert status == 400 and "分辨率" in body["error"]
    status, body = console.client.post("/api/simulation", grid_payload(output="latitude_time"))
    assert status == 400 and "缺少时变剖面参数" in body["error"]


def run_and_retain(console: Console, payload: dict[str, Any]) -> str:
    """提交一次模拟，返回新结果组 ID（同一轮里结果库按类型保留）。"""
    status, job = console.client.post("/api/simulation", payload)
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    status, library = console.client.get(f"/api/library?kind={finished['result']['kind']}")
    assert status == 200 and library["results"]
    return library["results"][0]["id"]


def test_series_difference_views_switch_and_require_a_pair(
    console_factory: Callable[..., Console],
) -> None:
    """定点时序的两组结果可按同一 UTC 轴出绝对差、相对差与对数比。"""
    console = console_factory(adapters=(ExampleAdapter("first"),))
    stamps = [f"2025-01-01T{hour:02d}:00:00Z" for hour in (12, 13, 14, 15)]
    series = {
        "end": "2025-01-01T15:00:00Z",
        "step_hours": 1,
        "latitude": 31.2304,
        "longitude": 121.4737,
    }

    def payload(flux: float, filename: str) -> dict[str, Any]:
        return grid_payload(
            models=[{"model": "first", "mode": "manual"}],
            output="time_series",
            series=series,
            manual_files=[upload_flux(console.client, stamps, flux, filename=filename)],
        )

    # B 组驱动较小，A 组驱动较大，差值恒为正，便于核对符号。
    group_b = run_and_retain(console, payload(10.0, "series-b.csv"))
    group_a = run_and_retain(console, payload(12.0, "series-a.csv"))
    pair = f"{group_a},{group_b}"

    status, overlay = console.client.get(f"/api/series?scale=log&results={pair}&view=overlay")
    assert status == 200, overlay
    assert overlay["view"] == "overlay"
    assert [view["key"] for view in overlay["views"]] == [
        "overlay",
        "diff:absolute",
        "diff:relative",
        "diff:log10",
    ]

    status, reversed_pair = console.client.get(
        f"/api/series?results={pair}&a={group_b}:first&b={group_a}:first"
    )
    assert status == 200
    assert reversed_pair["diagnostics"][1].startswith("first (B) ·")
    assert reversed_pair["diagnostics"][2].startswith("first (A) ·")

    expected = {
        "absolute": ("A − B", "kg m-3"),
        "relative": ("100 × (A − B) / B", "%"),
        "log10": ("log10(A / B)", "1"),
    }
    for key, (formula, unit) in expected.items():
        status, view = console.client.get(f"/api/series?scale=log&results={pair}&view=diff:{key}")
        assert status == 200, view
        assert view["mode"] == "difference" and view["view"] == f"diff:{key}"
        assert view["formula"] == formula and view["unit"] == unit
        assert image_bytes(view).startswith(PNG_SIGNATURE)
        lines = "\n".join(view["diagnostics"])
        assert "两组 UTC 采样与位置一致" in lines
        assert "屏蔽 0 点" in lines

    # 视图重新切回叠加不需要另外的接口，默认视图永远可用。
    status, again = console.client.get(f"/api/series?scale=log&results={pair}")
    assert status == 200 and again["view"] == "overlay"

    status, body = console.client.get(f"/api/series?results={group_a}&view=diff:absolute")
    assert status == 400 and "恰好选择两组" in body["error"]
    status, body = console.client.get(f"/api/series?results={pair}&view=diff:bogus")
    assert status == 400 and "未知差值类型" in body["error"]

    # 位置不同则两组不可配对：视图清单只剩叠加，直接请求差值会得到明确原因。
    elsewhere = payload(10.0, "series-c.csv")
    elsewhere["series"] = {**series, "latitude": 10.0}
    group_c = run_and_retain(console, elsewhere)
    status, mixed = console.client.get(f"/api/series?results={group_a},{group_c}&view=overlay")
    assert status == 200
    assert [view["key"] for view in mixed["views"]] == ["overlay"]
    status, body = console.client.get(f"/api/series?results={group_a},{group_c}&view=diff:absolute")
    assert status == 400 and "同一 UTC 轴" in body["error"]


def test_series_comparison_pairs_explicit_models_and_reports_deviations(
    console_factory: Callable[..., Console],
) -> None:
    """同一组结果的两个模型可用 A/B 指定，差值方向与偏差统计随交换改变。"""
    console = console_factory()
    series = {
        "end": "2025-01-01T15:00:00Z",
        "step_hours": 1,
        "latitude": 10.0,
        "longitude": 20.0,
    }
    group = run_and_retain(console, grid_payload(output="time_series", series=series))
    first, second = f"{group}:first", f"{group}:second"

    status, overlay = console.client.get(f"/api/series?scale=log&results={group}")
    assert status == 200, overlay
    assert overlay["selection"] == {
        "results": [group],
        "a": first,
        "b": second,
        "quantity": "density",
    }
    assert [view["key"] for view in overlay["views"]] == [
        "overlay",
        "diff:absolute",
        "diff:relative",
        "diff:log10",
    ]
    analysis = overlay["analysis"]
    assert analysis["aligned"] is True
    assert [row["role"] for row in analysis["rows"]] == ["A", "B"]
    assert analysis["rows"][0]["absolute"]["mean"] == pytest.approx(-1e-15, rel=1e-9)
    assert analysis["rows"][1]["absolute"]["mean"] == pytest.approx(0.0, abs=1e-30)
    assert analysis["rows"][0]["total_points"] == 4
    assert f"参照模型 · {analysis['reference']['model_name']}" in analysis["messages"][0]

    status, view = console.client.get(
        f"/api/series?scale=log&results={group}&a={first}&b={second}&view=diff:absolute"
    )
    assert status == 200, view
    assert view["mode"] == "difference" and view["formula"] == "A − B"
    assert image_bytes(view).startswith(PNG_SIGNATURE)

    # 交换 A/B：绝对偏差反号，相对偏差的分母改为原来的 A。
    status, swapped = console.client.get(
        f"/api/series?scale=log&results={group}&a={second}&b={first}"
    )
    assert status == 200, swapped
    assert swapped["selection"]["a"] == second and swapped["selection"]["b"] == first
    assert swapped["analysis"]["rows"][0]["absolute"]["mean"] == pytest.approx(1e-15, rel=1e-9)
    assert "second − first" in swapped["analysis"]["messages"][0]
    assert "log10(second / first)" in swapped["views"][-1]["label"]

    status, body = console.client.get(f"/api/series?results={group}&a={group}:missing&b={second}")
    assert status == 400 and "不包含该模型" in body["error"]
    status, body = console.client.get(f"/api/series?results={group}&b={second}")
    assert status == 400 and "请先选择 A 模型" in body["error"]

    # 只有一个模型时没有可配对的 B；直接请求差值须写明原因。
    single = run_and_retain(
        console,
        grid_payload(
            models=[{"model": "first", "mode": "database", "options": {}}],
            output="time_series",
            series=series,
        ),
    )
    status, body = console.client.get(f"/api/series?results={single}&view=diff:absolute")
    assert status == 400 and "恰好选择两组" in body["error"]

    # A/B 可以跨结果组：单模型组 A 与另一单模型组 B 仍能按显式模型对出差值。
    second_only = run_and_retain(
        console,
        grid_payload(
            models=[{"model": "second", "mode": "automatic", "options": {}}],
            output="time_series",
            series=series,
        ),
    )
    cross = f"{single},{second_only}"
    status, body = console.client.get(
        f"/api/series?scale=log&results={cross}"
        f"&a={single}:first&b={second_only}:second&view=diff:absolute"
    )
    assert status == 200, body
    assert body["mode"] == "difference" and body["formula"] == "A − B"
    status, body = console.client.get(f"/api/series?scale=log&results={cross}")
    assert status == 200, body
    assert body["analysis"]["aligned"] is True
    assert [row["model_name"] for row in body["analysis"]["rows"]] == ["first", "second"]


def test_series_comparison_offers_saved_perturbation_values(
    console_factory: Callable[..., Console],
) -> None:
    """扰动值作为比较量：只画已保存的 Δρ，未计算的模型如实说明且不补零。"""
    console = console_factory()
    series = {
        "end": "2025-01-01T15:00:00Z",
        "step_hours": 1,
        "latitude": 10.0,
        "longitude": 20.0,
    }
    group = run_and_retain(console, grid_payload(output="time_series", series=series))
    first, second = f"{group}:first", f"{group}:second"
    url = f"/api/series?scale=log&results={group}&a={first}&b={second}&quantity=perturbation"
    status, body = console.client.get(url)
    assert status == 400 and "没有已保存的扰动值" in body["error"]

    status, job = console.client.post(
        "/api/perturbation",
        {
            **perturbation_source(console.client, "first"),
            "model": "first",
            "reference": {"flux": 1},
        },
    )
    assert status == 202, job
    assert wait_job(console.client, job["id"])["status"] == "completed"

    status, partial = console.client.get(url)
    assert status == 200, partial
    assert partial["mode"] == "perturbation" and partial["curves"] == 1
    assert image_bytes(partial).startswith(PNG_SIGNATURE)
    assert "以下模型没有可用的扰动值" in "\n".join(partial["diagnostics"])
    assert "second" in "\n".join(partial["diagnostics"])
    quantities = {item["key"]: item for item in partial["quantities"]}
    assert quantities["density"]["available"] is True
    assert quantities["perturbation"]["available"] is True
    assert "参考运行" in "\n".join(partial["diagnostics"])
    # 只有 A 有记录：差值视图列不出来，强制请求要写明缺哪一侧。
    assert [view["key"] for view in partial["views"]] == ["overlay"]
    assert partial["analysis"] is None
    status, body = console.client.get(f"{url}&view=diff:absolute")
    assert status == 400 and "扰动值差值需要 A、B 都有已保存的 Δρ" in body["error"]

    status, job = console.client.post(
        "/api/perturbation",
        {
            **perturbation_source(console.client, "second"),
            "model": "second",
            "reference": {"flux": 2},
        },
    )
    assert status == 202, job
    assert wait_job(console.client, job["id"])["status"] == "completed"
    status, both = console.client.get(url)
    assert status == 200, both
    assert both["curves"] == 2
    assert "以下模型没有可用的扰动值" not in "\n".join(both["diagnostics"])
    # 两侧都有 Δρ 后，扰动值给出与密度同形的三种差值视图。
    assert [view["key"] for view in both["views"]] == [
        "overlay",
        "diff:absolute",
        "diff:relative",
        "diff:log10",
    ]
    analysis = both["analysis"]
    assert analysis["quantity"] == "perturbation"
    assert analysis["aligned"] is True
    assert [row["role"] for row in analysis["rows"]] == ["A", "B"]
    assert analysis["rows"][0]["total_points"] == 4
    assert "Δρ_A − Δρ_B" in analysis["formula"]["absolute"]
    assert "|Δρ_B|" in analysis["formula"]["relative"]
    assert "Δρ" in "\n".join(analysis["messages"])

    status, absolute = console.client.get(f"{url}&view=diff:absolute")
    assert status == 200, absolute
    assert absolute["formula"] == "Δρ_A − Δρ_B" and absolute["unit"] == "kg m-3"
    assert absolute["mode"] == "difference" and absolute["curves"] == 1
    assert image_bytes(absolute).startswith(PNG_SIGNATURE)
    assert "差值对象是两侧已保存的 Δρ" in "\n".join(absolute["diagnostics"])

    status, relative = console.client.get(f"{url}&view=diff:relative")
    assert status == 200, relative
    assert relative["formula"] == "100 × (Δρ_A − Δρ_B) / |Δρ_B|" and relative["unit"] == "%"
    status, ratio = console.client.get(f"{url}&view=diff:log10")
    assert status == 200, ratio
    assert ratio["formula"] == "log10(|Δρ_A| / |Δρ_B|)" and ratio["unit"] == "1"
    assert "log10(|Δρ(first)| / |Δρ(second)|)" in ratio["diagnostics"][0]

    # 换回密度后仍是密度的公式与统计，扰动值不改变原有行为。
    status, density = console.client.get(f"{url.replace('&quantity=perturbation', '')}")
    assert status == 200, density
    assert density["selection"]["quantity"] == "density"
    assert density["analysis"]["formula"]["absolute"] == "A − B"


def test_section_difference_views_switch_and_reject_mismatched_lines(
    console_factory: Callable[..., Console],
) -> None:
    """时变剖面的两组结果可出三种差值视图，剖面线不同则只保留并列分面。"""
    console = console_factory(adapters=(ExampleAdapter("first"),))
    stamps = [f"2025-01-01T{hour:02d}:00:00Z" for hour in (12, 13, 14, 15)]
    # CSV 每个时刻一行，沿整条剖面线广播。

    def payload(flux: float, filename: str, *, fixed: float) -> dict[str, Any]:
        return grid_payload(
            models=[{"model": "first", "mode": "manual"}],
            output="latitude_time",
            section={
                "end": "2025-01-01T15:00:00Z",
                "step_hours": 1,
                "fixed": fixed,
                "resolution_deg": 5,
            },
            manual_files=[upload_flux(console.client, stamps, flux, filename=filename)],
        )

    group_b = run_and_retain(console, payload(10.0, "section-b.csv", fixed=121.4737))
    group_a = run_and_retain(console, payload(12.0, "section-a.csv", fixed=121.4737))
    pair = f"{group_a},{group_b}"

    status, panels = console.client.get(f"/api/section?scale=log10&results={pair}")
    assert status == 200, panels
    assert panels["view"] == "panels"
    assert [view["key"] for view in panels["views"]] == [
        "panels",
        "diff:absolute",
        "diff:relative",
        "diff:log10",
    ]

    for key in ("absolute", "relative", "log10"):
        status, view = console.client.get(
            f"/api/section?scale=log10&results={pair}&view=diff:{key}"
        )
        assert status == 200, view
        assert view["mode"] == "difference" and view["view"] == f"diff:{key}"
        assert image_bytes(view).startswith(PNG_SIGNATURE)
        lines = "\n".join(view["diagnostics"])
        assert "两组剖面同轴、同线、同高度" in lines
        assert "屏蔽 0 点" in lines

    status, body = console.client.get(f"/api/section?results={group_a}&view=diff:absolute")
    assert status == 400 and "恰好选择两组" in body["error"]

    # 只选一组时并列分面照常可用，差值视图不出现在清单里。
    status, single = console.client.get(f"/api/section?scale=log10&results={group_a}&view=panels")
    assert status == 200, single
    assert [view["key"] for view in single["views"]] == ["panels"]

    # 同方向、不同剖面线的两组无法逐点相减，报错要指出是哪一条不一致。
    other_line = run_and_retain(console, payload(10.0, "section-c.csv", fixed=100.0))
    status, body = console.client.get(
        f"/api/section?results={group_a},{other_line}&view=diff:absolute"
    )
    assert status == 400 and "相同的固定坐标" in body["error"]


def test_section_comparison_pairs_explicit_models_and_reports_deviations(
    console_factory: Callable[..., Console],
) -> None:
    """剖面按 A/B 指定不同模型：相对差方向、统计与掩膜和时序同一套规则。"""
    console = console_factory()
    stamps = [f"2025-01-01T{hour:02d}:00:00Z" for hour in (12, 13, 14, 15)]
    points = 37  # 5° 分辨率的纬度格点数

    def payload(model: str, flux: float, filename: str, *, fixed: float = 121.4737) -> dict:
        return grid_payload(
            models=[{"model": model, "mode": "manual"}],
            output="latitude_time",
            section={
                "end": "2025-01-01T15:00:00Z",
                "step_hours": 1,
                "fixed": fixed,
                "resolution_deg": 5,
            },
            manual_files=[upload_flux(console.client, stamps, flux, model, filename=filename)],
        )

    group_b = run_and_retain(console, payload("first", 10.0, "section-pair-b.csv"))
    group_a = run_and_retain(console, payload("second", 12.0, "section-pair-a.csv"))
    pair = f"{group_a},{group_b}"

    status, panels = console.client.get(f"/api/section?scale=log10&results={pair}")
    assert status == 200, panels
    # 两组各只有一个模型，且模型不同：旧的逐模型配对无法成立，A/B 让相对差仍可用。
    assert [view["key"] for view in panels["views"]] == [
        "panels",
        "diff:absolute",
        "diff:relative",
        "diff:log10",
    ]
    selection = panels["selection"]
    assert selection == {
        "results": [group_a, group_b],
        "a": f"{group_a}:second",
        "b": f"{group_b}:first",
        "quantity": "density",
    }
    analysis = panels["analysis"]
    assert analysis["aligned"] is True
    assert [row["role"] for row in analysis["rows"]] == ["A", "B"]
    assert analysis["rows"][0]["result_id"] == group_a
    assert analysis["reference"]["result_id"] == group_b
    # 剖面按 time × 剖面线 计数，与时序按采样点计数的口径一致。
    assert analysis["rows"][0]["total_points"] == 4 * points
    assert analysis["rows"][0]["absolute"]["mean"] > 0
    assert analysis["rows"][1]["absolute"]["mean"] == pytest.approx(0.0, abs=1e-30)
    assert f"参照模型 · {analysis['reference']['model_name']}" in analysis["messages"][0]

    status, relative = console.client.get(
        f"/api/section?scale=log10&results={pair}&view=diff:relative"
    )
    assert status == 200, relative
    assert relative["formula"] == "100 × (A − B) / B" and relative["unit"] == "%"
    assert image_bytes(relative).startswith(PNG_SIGNATURE)
    lines = "\n".join(relative["diagnostics"])
    assert "100 × (second − first) / first" in lines
    assert "屏蔽 0 点" in lines

    # 交换 A/B：参照改为原来的 A，绝对偏差整行反号。
    status, swapped = console.client.get(
        f"/api/section?scale=log10&results={pair}&a={group_b}:first&b={group_a}:second"
    )
    assert status == 200, swapped
    assert swapped["selection"]["a"] == f"{group_b}:first"
    assert swapped["analysis"]["reference"]["result_id"] == group_a
    forward_mean = float(analysis["rows"][0]["absolute"]["mean"])
    assert float(swapped["analysis"]["rows"][0]["absolute"]["mean"]) == pytest.approx(
        -forward_mean, rel=1e-9
    )

    # 边界：只给 B、引用不存在的模型、剖面线不同，都要明确报错而不是出空图。
    status, body = console.client.get(f"/api/section?results={pair}&b={group_b}:first")
    assert status == 400 and "请先选择 A 模型" in body["error"]
    status, body = console.client.get(
        f"/api/section?results={pair}&a={group_a}:missing&b={group_b}:first"
    )
    assert status == 400 and "不包含该模型" in body["error"]
    other_line = run_and_retain(console, payload("second", 12.0, "section-pair-c.csv", fixed=100.0))
    status, body = console.client.get(
        f"/api/section?results={group_a},{other_line}"
        f"&a={other_line}:second&b={group_a}:second&view=diff:relative"
    )
    assert status == 400 and "相同的固定坐标" in body["error"]


def test_section_comparison_offers_saved_perturbation_values(
    console_factory: Callable[..., Console],
) -> None:
    """时变剖面的比较量可选扰动值：只并列已保存的 Δρ，未计算的模型如实说明。"""
    console = console_factory()
    stamps = [f"2025-01-01T{hour:02d}:00:00Z" for hour in (12, 13, 14, 15)]
    points = 37  # 5° 分辨率的纬度格点数

    def payload(model: str, flux: float, filename: str) -> dict[str, Any]:
        return grid_payload(
            models=[{"model": model, "mode": "manual"}],
            output="latitude_time",
            section={
                "end": "2025-01-01T15:00:00Z",
                "step_hours": 1,
                "fixed": 121.4737,
                "resolution_deg": 5,
            },
            manual_files=[upload_flux(console.client, stamps, flux, model, filename=filename)],
        )

    group_b = run_and_retain(console, payload("first", 10.0, "section-dr-b.csv"))
    group_a = run_and_retain(console, payload("second", 12.0, "section-dr-a.csv"))
    base = (
        f"/api/section?scale=log10&results={group_a},{group_b}&a={group_a}:second&b={group_b}:first"
    )

    # 未计算时扰动值不可选，但比较量清单本身要在，密度仍是默认值。
    status, before = console.client.get(f"{base}&quantity=density")
    assert status == 200, before
    quantities = {item["key"]: item["available"] for item in before["quantities"]}
    assert quantities == {"density": True, "perturbation": False}, quantities
    assert before["selection"]["quantity"] == "density"

    status, body = console.client.get(f"{base}&quantity=perturbation")
    assert status == 400 and "没有已保存的扰动值" in body["error"]

    status, job = console.client.post(
        "/api/perturbation",
        {
            **perturbation_source(console.client, "second"),
            "model": "second",
            "reference": {"flux": 2},
        },
    )
    assert status == 202, job
    assert wait_job(console.client, job["id"])["status"] == "completed"

    status, partial = console.client.get(f"{base}&quantity=perturbation")
    assert status == 200, partial
    assert partial["mode"] == "perturbation" and partial["panels"] == 1
    assert image_bytes(partial).startswith(PNG_SIGNATURE)
    lines = "\n".join(partial["diagnostics"])
    assert "以下模型没有可用的扰动值" in lines and "first" in lines
    assert "参考运行" in lines
    assert partial["analysis"] is None
    assert [view["key"] for view in partial["views"]] == ["panels"]
    assert partial["selection"]["quantity"] == "perturbation"
    quantities = {item["key"]: item["available"] for item in partial["quantities"]}
    assert quantities == {"density": True, "perturbation": True}, quantities

    # 清空内存缓存后仍能恢复：剖面指纹包含方向、固定坐标与分辨率。
    console.state.perturbations.clear()
    status, restored = console.client.get(f"{base}&quantity=perturbation")
    assert status == 200, restored
    assert restored["panels"] == 1
    assert "参考运行" in "\n".join(restored["diagnostics"])

    # 只有 B 有记录：差值视图列不出来，强制请求要写明缺哪一侧；换回密度后差值视图与统计表照常恢复。
    status, body = console.client.get(f"{base}&quantity=perturbation&view=diff:relative")
    assert status == 400 and "扰动值差值需要 A、B 都有已保存的 Δρ" in body["error"]
    assert "first" in body["error"]
    status, density = console.client.get(f"{base}&quantity=density")
    assert status == 200, density
    assert [view["key"] for view in density["views"]] == [
        "panels",
        "diff:absolute",
        "diff:relative",
        "diff:log10",
    ]
    assert density["analysis"]["aligned"] is True
    assert density["analysis"]["rows"][0]["total_points"] == 4 * points


def test_section_perturbation_difference_views_use_saved_deltas(
    console_factory: Callable[..., Console],
) -> None:
    """两个模型都有 Δρ 后，剖面差值视图作用于 Δρ 而不是密度。"""
    console = console_factory()
    stamps = [f"2025-01-01T{hour:02d}:00:00Z" for hour in (12, 13, 14, 15)]
    points = 37  # 5° 分辨率的纬度格点数
    payload = grid_payload(
        models=[
            {"model": "first", "mode": "manual"},
            {"model": "second", "mode": "manual"},
        ],
        output="latitude_time",
        section={
            "end": "2025-01-01T15:00:00Z",
            "step_hours": 1,
            "fixed": 121.4737,
            "resolution_deg": 5,
        },
        manual_files=[
            upload_flux(console.client, stamps, 10.0),
            upload_flux(console.client, stamps, 12.0, "second"),
        ],
    )
    group = run_and_retain(console, payload)
    for model in ("first", "second"):
        status, job = console.client.post(
            "/api/perturbation",
            {
                **perturbation_source(console.client, model),
                "model": model,
                "reference": {"flux": 3},
            },
        )
        assert status == 202, job
        assert wait_job(console.client, job["id"])["status"] == "completed"

    base = f"/api/section?scale=log10&results={group}&quantity=perturbation"
    status, panels = console.client.get(base)
    assert status == 200, panels
    assert panels["mode"] == "perturbation" and panels["panels"] == 2
    assert [view["key"] for view in panels["views"]] == [
        "panels",
        "diff:absolute",
        "diff:relative",
        "diff:log10",
    ]
    assert panels["selection"]["quantity"] == "perturbation"
    analysis = panels["analysis"]
    assert analysis["quantity"] == "perturbation"
    assert analysis["aligned"] is True
    assert [row["role"] for row in analysis["rows"]] == ["A", "B"]
    assert analysis["rows"][0]["total_points"] == 4 * points
    assert "|Δρ_B|" in analysis["formula"]["relative"]

    status, relative = console.client.get(f"{base}&view=diff:relative")
    assert status == 200, relative
    assert relative["formula"] == "100 × (Δρ_A − Δρ_B) / |Δρ_B|"
    assert relative["unit"] == "%" and relative["panels"] == 1
    assert image_bytes(relative).startswith(PNG_SIGNATURE)
    lines = "\n".join(relative["diagnostics"])
    assert "差值对象是两侧已保存的 Δρ" in lines
    assert "100 × (Δρ(first) − Δρ(second)) / |Δρ(second)|" in lines

    for key, formula, unit in (
        ("absolute", "Δρ_A − Δρ_B", "kg m-3"),
        ("log10", "log10(|Δρ_A| / |Δρ_B|)", "1"),
    ):
        status, view = console.client.get(f"{base}&view=diff:{key}")
        assert status == 200, view
        assert view["formula"] == formula and view["unit"] == unit
        assert image_bytes(view).startswith(PNG_SIGNATURE)


def test_manual_validation_altitude_guard_and_cancellation(
    console_factory: Callable[..., Console], tmp_path: Path
) -> None:
    left = ExampleAdapter("first", delay=0.4)
    right = ExampleAdapter("second", delay=0.4)
    console = console_factory(adapters=(left, right))

    status, body = console.client.post(
        "/api/simulation",
        grid_payload(altitude_km=80, models=[{"model": "first", "mode": "automatic"}]),
    )
    assert status == 400 and "允许范围" in body["error"]

    status, body = console.client.post(
        "/api/simulation", grid_payload(models=[{"model": "first", "mode": "manual"}])
    )
    assert status == 400 and "Manual" in body["error"]

    payload = grid_payload(
        models=[{"model": "first", "mode": "manual"}],
        manual_files=[upload_flux(console.client, [TIME], unit="K")],
    )
    status, body = console.client.post("/api/manual/preview", payload)
    assert status == 202, body
    failed = wait_job(console.client, body["id"])
    assert failed["status"] == "failed" and "flux" in failed["error"]

    doc = upload_flux(console.client, [TIME])
    payload["manual_files"] = [doc]
    status, preview = console.client.post("/api/manual/preview", payload)
    assert status == 202, preview
    result = wait_job(console.client, preview["id"])["result"]
    assert list(result) == ["first"]
    assert "flux (sfu)" in result["first"]["columns"]
    archive = console.state.settings.data_root / "raw" / "manual"
    assert not archive.exists()

    status, job = console.client.post("/api/simulation", payload)
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    assert (archive / f"{doc['sha256']}.csv").is_file()

    slow = grid_payload(
        models=[{"model": "first", "mode": "automatic"}],
        resolution_deg=1,
        time="2025-01-02T00:00:00Z",
    )
    status, running = console.client.post("/api/simulation", slow)
    assert status == 202
    status, conflict = console.client.post("/api/simulation", slow)
    assert status == 409 and "后台任务" in conflict["error"]
    status, cancelled = console.client.post("/api/job/cancel", {"id": running["id"]})
    assert status == 200 and cancelled["message"].startswith("正在取消")
    finished = wait_job(console.client, running["id"])
    assert finished["status"] == "cancelled"
    status, history = console.client.get("/api/history")
    assert any(row["status"] == "cancelled" for row in history["runs"])


def test_export_history_open_and_rerun(
    console_factory: Callable[..., Console], tmp_path: Path
) -> None:
    console = console_factory()
    status, job = console.client.post("/api/simulation", grid_payload())
    assert status == 202
    assert wait_job(console.client, job["id"])["status"] == "completed"
    run_ids = [field.run_id for field in console.state.grid.fields]  # type: ignore[union-attr]
    task_id = str(console.state.grid.records[0]["task_id"])  # type: ignore[union-attr]

    export_root = tmp_path / "exports"
    status, job = console.client.post("/api/export", {"directory": str(export_root)})
    assert status == 202, job
    exported = wait_job(console.client, job["id"])
    assert exported["status"] == "completed", exported
    bundle = Path(exported["result"]["path"])
    assert bundle.is_dir()
    assert exported["result"]["count"] == 13
    assert len(list(bundle.iterdir())) == 14
    assert (bundle / "summary.json").is_file()

    status, history = console.client.get(f"/api/history?task={task_id}")
    assert status == 200 and len(history["runs"]) == 2
    assert {row["run_id"] for row in history["runs"]} == set(run_ids)

    status, details = console.client.post("/api/history/details", {"run_ids": run_ids})
    assert status == 200 and len(details["details"]) == 2

    status, job = console.client.post("/api/history/open", {"run_ids": run_ids})
    assert status == 202, job
    opened = wait_job(console.client, job["id"])
    assert opened["status"] == "completed"
    assert [field["run_id"] for field in opened["result"]["fields"]] == run_ids

    status, job = console.client.post("/api/history/rerun", {"run_ids": run_ids})
    assert status == 202, job
    replayed = wait_job(console.client, job["id"])
    assert replayed["status"] == "completed", replayed
    assert [record["status"] for record in replayed["result"]["records"]] == [
        "cache_hit",
        "cache_hit",
    ]
    assert [record["request"]["rerun_of"] for record in replayed["result"]["records"]] == run_ids


def test_history_reopens_persisted_results(console_factory: Callable[..., Console]) -> None:
    first = console_factory()
    status, job = first.client.post("/api/simulation", grid_payload())
    assert status == 202
    assert wait_job(first.client, job["id"])["status"] == "completed"
    run_ids = [field.run_id for field in first.state.grid.fields]  # type: ignore[union-attr]
    root = first.state.settings.data_root
    first.stop()

    second = console_factory(AppSettings(data_root=root))
    status, job = second.client.post("/api/history/open", {"run_ids": run_ids})
    assert status == 202, job
    opened = wait_job(second.client, job["id"])
    assert opened["status"] == "completed", opened
    assert [field["run_id"] for field in opened["result"]["fields"]] == run_ids
    status, view = second.client.get("/api/map?page=grid&view=both")
    assert len(view["axes"]) == 2


def test_sync_retry_browse_and_csv_export(
    console_factory: Callable[..., Console], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = {"fail": True}

    def handler(_request: httpx.Request) -> httpx.Response:
        if state["fail"]:
            raise httpx.ConnectError("fixture offline")
        return httpx.Response(
            200, json={"datetime": ["2025-01-01T00:00:00Z"], "Kp": [3.0], "status": ["def"]}
        )

    calls = mock_http(monkeypatch, handler)
    console = console_factory(
        AppSettings(
            data_root=tmp_path / "sync-data",
            sync_max_attempts=1,
            sync_min_request_interval_seconds=0,
        )
    )
    window = {"start": "2025-01-01T00:00:00Z", "end": "2025-01-01T03:00:00Z"}
    status, job = console.client.post(
        "/api/sync", {"source": "gfz", "product_id": "Kp", "mode": "online", **window}
    )
    assert status == 202, job
    failed = wait_job(console.client, job["id"])
    assert failed["status"] == "completed"
    assert len(calls) == 1
    assert "fixture offline" in "\n".join(failed["result"]["lines"])
    assert any("failed" in str(row) for row in failed["result"]["jobs"]["rows"])

    state["fail"] = False
    status, job = console.client.post(
        "/api/sync", {"source": "gfz", "product_id": "Kp", "mode": "manual", **window}
    )
    retried = wait_job(console.client, job["id"])
    assert retried["status"] == "completed"
    assert len(calls) == 2
    assert any("available" in line for line in retried["result"]["lines"])

    status, body = console.client.post("/api/settings", {"source": "gfz", "enabled": False})
    assert status == 200 and "gfz" in body["disabled_sources"]
    status, body = console.client.post(
        "/api/sync", {"source": "gfz", "product_id": "Kp", "mode": "online", **window}
    )
    assert status == 400 and "已停用" in body["error"]
    console.client.post("/api/settings", {"source": "gfz", "enabled": True})

    status, job = console.client.post("/api/browse", window)
    assert status == 202, job
    browsed = wait_job(console.client, job["id"])
    assert browsed["status"] == "completed", browsed
    assert browsed["result"]["count"] == 1
    assert browsed["result"]["rows"][0][6] == "gfz"
    assert image_bytes(browsed["result"]).startswith(PNG_SIGNATURE)
    assert browsed["result"]["window"]["start"] == "2025-01-01T00:00:00Z"
    assert [axis["parameter"] for axis in browsed["result"]["axes"]] == ["Kp"]

    status, probe = console.client.get(
        "/api/browse/probe?parameter=Kp&time=2025-01-01T00%3A10%3A00Z"
    )
    assert status == 200, probe
    assert probe["parameter"] == "Kp"
    assert probe["time"].startswith("2025-01-01T00:00:00")
    assert [row["value"] for row in probe["samples"]] == [3.0]
    status, body = console.client.get(
        "/api/browse/probe?parameter=unknown&time=2025-01-01T00%3A10%3A00Z"
    )
    assert status == 400 and "参数" in body["error"]

    for query in ("", "?parameter=Kp&time=bad"):
        assert console.client.get("/api/browse/probe" + query)[0] == 400
    status, job = console.client.post(
        "/api/browse",
        dict(window, source="gfz", product_id="Kp", parameters=["Kp"], cadence_seconds=10800),
    )
    assert status == 202
    assert wait_job(console.client, job["id"])["result"]["count"] == 1
    assert console.client.post("/api/browse/export", {"path": "bad.txt"})[0] == 400
    status, job = console.client.post("/api/browse/export", {})
    assert status == 202
    assert wait_job(console.client, job["id"])["status"] == "completed"
    assert len(list((tmp_path / "sync-data" / "exports").glob("observations-*.csv"))) == 1

    output = tmp_path / "observations.csv"
    status, job = console.client.post("/api/browse/export", {"path": "observations.csv"})
    assert status == 202
    exported = wait_job(console.client, job["id"])
    assert exported["status"] == "completed"
    assert output.is_file() and "gfz" in output.read_text()


def gfz_handler(request: httpx.Request) -> httpx.Response:
    """Answer any GFZ index request with one definitive sample."""
    index = request.url.params["index"]
    return httpx.Response(
        200,
        json={"datetime": ["2025-01-01T00:00:00Z"], index: [3.0], "status": ["def"]},
    )


def test_sync_overview_lists_sources_and_yearly_parameters(
    console_factory: Callable[..., Console], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = mock_http(monkeypatch, gfz_handler)
    console = console_factory(
        AppSettings(
            data_root=tmp_path / "overview-data",
            sync_max_attempts=1,
            sync_min_request_interval_seconds=0,
        )
    )
    status, overview = console.client.get("/api/sync/overview")
    assert status == 200, overview
    assert [item["source"] for item in overview["sources"]] == [
        "gfz",
        "jb2008",
        "kyoto",
        "omni",
    ]
    assert all(item["first_utc"] is None and item["rows"] == 0 for item in overview["sources"])
    assert [item["product_id"] for item in overview["sources"][0]["products"]] == [
        "Kp",
        "ap",
        "Ap",
        "Fobs",
        "Fadj",
    ]

    window = {"start": "2025-01-01T00:00:00Z", "end": "2025-01-01T03:00:00Z"}
    status, job = console.client.post(
        "/api/sync/batch", {"scope": "source", "source": "gfz", "mode": "full", **window}
    )
    assert status == 202, job
    completed = wait_job(console.client, job["id"])
    assert completed["status"] == "completed", completed
    assert len(calls) == 5
    result = completed["result"]
    assert result["summary"] == {
        "products": 5,
        "downloaded": 5,
        "failed": 0,
        "skipped": 0,
        "rows": 5,
    }
    assert {row[2] for row in result["targets"]["rows"]} == {"已下载"}
    assert all(row[4] == "覆盖完整" for row in result["targets"]["rows"])
    assert result["lines"][0].startswith("全量下载 · 所选数据源")
    assert "image" not in result

    status, overview = console.client.get("/api/sync/overview")
    gfz = overview["sources"][0]
    assert gfz["rows"] == 5
    assert gfz["first_utc"] == "2025-01-01T00:00:00Z"
    assert gfz["last_utc"] == "2025-01-01T00:00:00Z"
    kp = next(item for item in gfz["products"] if item["product_id"] == "Kp")
    assert kp["parameters"] == ["Kp"]
    assert [
        (period["label"], period["parameters"], period["rows"]) for period in kp["periods"]
    ] == [("2025", ["Kp"], 1)]
    omni = next(item for item in overview["sources"] if item["source"] == "omni")
    assert omni["rows"] == 0 and omni["first_utc"] is None

    status, job = console.client.post(
        "/api/sync/batch", {"scope": "source", "source": "gfz", "mode": "missing", **window}
    )
    patched = wait_job(console.client, job["id"])
    assert patched["status"] == "completed", patched
    assert len(calls) == 5
    assert patched["result"]["summary"]["downloaded"] == 0
    assert {row[2] for row in patched["result"]["targets"]["rows"]} == {"无需下载"}


def test_sync_batch_all_sources_skips_disabled_and_isolates_failures(
    console_factory: Callable[..., Console], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = {"fail": False}

    def handler(request: httpx.Request) -> httpx.Response:
        if state["fail"] and request.url.params["index"] == "Kp":
            raise httpx.ConnectError("fixture offline")
        return gfz_handler(request)

    calls = mock_http(monkeypatch, handler)
    console = console_factory(
        AppSettings(
            data_root=tmp_path / "batch-data",
            sync_max_attempts=1,
            sync_min_request_interval_seconds=0,
        )
    )
    for source in ("omni", "kyoto", "jb2008"):
        status, body = console.client.post("/api/settings", {"source": source, "enabled": False})
        assert status == 200 and source in body["disabled_sources"]

    window = {"start": "2025-01-01T00:00:00Z", "end": "2025-01-01T03:00:00Z"}
    status, job = console.client.post("/api/sync/batch", {"scope": "all", "mode": "full", **window})
    assert status == 202, job
    completed = wait_job(console.client, job["id"])
    assert completed["status"] == "completed", completed
    result = completed["result"]
    assert result["summary"] == {
        "products": 15,
        "downloaded": 5,
        "failed": 0,
        "skipped": 10,
        "rows": 5,
    }
    assert len(calls) == 5
    skipped = [row for row in result["targets"]["rows"] if row[2] == "已跳过"]
    assert {row[0] for row in skipped} == {"omni", "kyoto", "jb2008"}

    state["fail"] = True
    status, job = console.client.post(
        "/api/sync/batch", {"scope": "source", "source": "gfz", "mode": "full", **window}
    )
    patched = wait_job(console.client, job["id"])
    failed = [row for row in patched["result"]["targets"]["rows"] if row[2] == "失败"]
    assert [row[1] for row in failed] == ["Kp"]
    assert patched["result"]["summary"]["failed"] == 1
    assert patched["result"]["summary"]["downloaded"] == 4
    assert patched["result"]["complete"] is False
    assert any("fixture offline" in line for line in patched["result"]["failed"])
    assert "image" not in patched["result"]

    status, body = console.client.post(
        "/api/sync/batch", {"scope": "source", "source": "kyoto", "mode": "missing", **window}
    )
    assert status == 400 and "已停用" in body["error"]
    status, body = console.client.post(
        "/api/sync/batch", {"scope": "source", "source": "unknown", "mode": "missing", **window}
    )
    assert status == 400 and "未知数据源" in body["error"]
    status, body = console.client.post(
        "/api/sync/batch", {"scope": "region", "source": "gfz", "mode": "full", **window}
    )
    assert status == 400 and "范围" in body["error"]
    status, body = console.client.post(
        "/api/sync/batch", {"scope": "source", "source": "gfz", "mode": "later", **window}
    )
    assert status == 400 and "下载方式" in body["error"]
    status, body = console.client.post(
        "/api/sync/batch",
        {
            "scope": "source",
            "source": "gfz",
            "mode": "missing",
            "start": "bad",
            "end": window["end"],
        },
    )
    assert status == 400 and "UTC 区间无效" in body["error"]


def test_sync_coverage_calendar_tracks_daily_density(
    console_factory: Callable[..., Console], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The calendar reports stored timestamps per UTC day, not a rendered image."""
    mock_http(monkeypatch, gfz_handler)
    console = console_factory(
        AppSettings(
            data_root=tmp_path / "calendar-data",
            sync_max_attempts=1,
            sync_min_request_interval_seconds=0,
        )
    )

    status, empty = console.client.get("/api/sync/coverage")
    assert status == 200, empty
    assert empty["days"] == [] and empty["total_samples"] == 0
    assert empty["first_day"] is None and empty["last_day"] is None
    assert empty["expected_per_day"] == 0 and empty["generated_at"]

    window = {"start": "2025-01-01T00:00:00Z", "end": "2025-01-01T03:00:00Z"}
    status, job = console.client.post(
        "/api/sync/batch", {"scope": "source", "source": "gfz", "mode": "full", **window}
    )
    assert status == 202, job
    assert wait_job(console.client, job["id"])["status"] == "completed"

    status, calendar = console.client.get("/api/sync/coverage?source=gfz")
    assert status == 200, calendar
    assert calendar["source"] == "gfz"
    assert (calendar["first_day"], calendar["last_day"]) == ("2025-01-01", "2025-01-01")
    assert calendar["total_samples"] == 5
    day = calendar["days"][0]
    assert (day["date"], day["samples"], day["products"]) == ("2025-01-01", 5, 5)
    # Kp/ap store a 3-hour cadence (8 samples a day), Ap/Fobs/Fadj one each.
    assert day["expected"] == 19
    assert day["level"] == 2
    products = {item["product_id"]: item for item in calendar["products"]}
    assert products["Kp"]["samples"] == 1 and products["Kp"]["days"] == 1
    assert products["Fadj"]["samples"] == 1

    status, every = console.client.get("/api/sync/coverage")
    assert status == 200 and every["source"] is None
    # Only products with local records join the density denominator.
    assert every["expected_per_day"] == calendar["expected_per_day"]
    assert len(every["products"]) == 15
    assert [(item["date"], item["samples"]) for item in every["days"]] == [("2025-01-01", 5)]

    status, body = console.client.get("/api/sync/coverage?source=unknown")
    assert status == 400 and "未知数据源" in body["error"]


def test_sync_page_exposes_one_window_and_four_actions() -> None:
    """The sync page keeps one shared download window, the source picker and four actions."""
    static = Path(__file__).resolve().parents[2] / "src/thermodensity/web/static"
    markup = (static / "index.html").read_text(encoding="utf-8")
    for identifier in (
        "sync-window-start",
        "sync-window-end",
        "sync-source",
        "sync-source-full",
        "sync-source-fill",
        "sync-all-full",
        "sync-all-fill",
        "sync-source-cards",
        "sync-periods",
        "sync-coverage-weeks",
        "sync-coverage-months",
        "sync-coverage-refresh",
        "sync-coverage-empty",
    ):
        assert f'id="{identifier}"' in markup
    assert markup.count('class="action"') == 4
    assert markup.count("下载时间段（UTC，左闭右开）") == 1
    assert 'id="sync-image"' not in markup
    for retired in ("sync-full-start", "sync-full-end", "sync-fill-start", "sync-fill-end"):
        assert retired not in markup


def test_sync_script_refreshes_coverage_after_every_job() -> None:
    """Coverage comes from the database and is re-read after each sync job."""
    static = Path(__file__).resolve().parents[2] / "src/thermodensity/web/static"
    script = (static / "app.js").read_text(encoding="utf-8")
    assert "api(`/api/sync/coverage" in script
    assert 'cache: "no-store"' in script
    assert "coverageSeq" in script

    render = script.split("async function renderSync(", 1)[1].split(
        "function buildSyncStatusFilter", 1
    )[0]
    assert "loadSyncOverview" in render and "loadSyncCoverage" in render

    after = script.split("async function afterJob(", 1)[1].split("async function resumeJob", 1)[0]
    assert 'job.kind === "sync"' in after
    assert "renderSync" in after
    assert 'job.status === "failed"' in after and 'job.status === "cancelled"' in after


def test_sync_script_reads_the_shared_window_for_every_mode() -> None:
    """No download mode or scope keeps a private window; all submit the shared one."""
    static = Path(__file__).resolve().parents[2] / "src/thermodensity/web/static"
    script = (static / "app.js").read_text(encoding="utf-8")
    for retired in ("sync-full-start", "sync-full-end", "sync-fill-start", "sync-fill-end"):
        assert retired not in script
    assert script.count('$("sync-window-start")') >= 2
    assert script.count('$("sync-window-end")') >= 2
    batch = script.split("async function startBatchSync(", 1)[1].split("/api/sync/batch", 1)[0]
    assert batch.count("syncWindow()") == 1
    assert 'api("/api/sync/batch", {' in script


def test_browse_page_uses_a_checkbox_parameter_group() -> None:
    """Each parameter is ticked separately; the chart draws one row per parameter."""
    static = Path(__file__).resolve().parents[2] / "src/thermodensity/web/static"
    markup = (static / "index.html").read_text(encoding="utf-8")
    for identifier in (
        "browse-parameters",
        "browse-param-search",
        "browse-param-count",
        "browse-param-all",
        "browse-param-none",
        "browse-chart-layer",
        "browse-crosshair",
        "browse-tooltip",
        "browse-chart-empty",
        "browse-table-empty",
        "browse-table-count",
    ):
        assert f'id="{identifier}"' in markup
    assert '<select id="browse-parameters"' not in markup
    assert markup.count("环境参数预览") == 2  # navigation entry and page heading


def test_browse_probe_needs_a_query(console_factory: Callable[..., Console]) -> None:
    console = console_factory()
    status, body = console.client.get(
        "/api/browse/probe?parameter=Dst&time=2025-01-01T00%3A00%3A00Z"
    )
    assert status == 400 and "请先查询" in body["error"]


def test_browse_script_reads_checked_parameters() -> None:
    """The query payload comes from the checkbox group, not a multi-select."""
    static = Path(__file__).resolve().parents[2] / "src/thermodensity/web/static"
    script = (static / "app.js").read_text(encoding="utf-8")
    assert "selectedOptions" not in script
    assert "#browse-parameters input[type=checkbox]" in script
    assert "param-grip" in script
    assert "pointerdown" in script
    assert "parameter_order" in script
    assert "/api/browse/probe" in script
    assert "mousemove" in script
    payload = script.split("async function startBrowse(", 1)[1].split("/api/browse", 1)[0]
    assert "readBrowseParameters()" in payload


def test_overview_reports_warnings_errors_and_failed_downloads(
    console_factory: Callable[..., Console],
) -> None:
    left = ExampleAdapter("first")
    right = ExampleAdapter("second")
    console = console_factory(adapters=(left, right))
    right.fail = True
    for adapter in (left, right):
        adapter.warnings = (f"{adapter.metadata.model_id} fixture warning",)

    status, job = console.client.post("/api/simulation", grid_payload())
    assert status == 202
    failed = wait_job(console.client, job["id"])
    assert failed["status"] == "failed"
    assert "simulated kernel error" in failed["error"]

    workspace = console.state.workspace
    data = workspace.data
    period = TimeWindow(parse_utc(TIME), parse_utc("2025-01-02T00:00:00Z"))
    record = data.repository.start_job(data.products[0], period, period.start)
    data.repository.fail_job(record, period.end, 1, "fixture download failure")

    status, overview = console.client.get("/api/overview")
    assert status == 200
    lines = overview["recent"]
    success = next(i for i, line in enumerate(lines) if "first · success" in line)
    failure = next(i for i, line in enumerate(lines) if "second · failed" in line)
    assert "警告：first fixture warning" in lines[success + 1]
    assert "simulated kernel error" in lines[failure]
    assert "警告：second fixture warning" in lines[failure + 1]
    assert any("fixture download failure" in line for line in lines)
    assert overview["stored"]["columns"][0] == "来源"


def test_settings_data_root_and_pinned_environment(
    console_factory: Callable[..., Console],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    console = console_factory()
    status, bootstrap = console.client.get("/api/bootstrap")
    assert bootstrap["models"][0]["enabled"] is True
    status, updated = console.client.post("/api/settings", {"model": "first", "enabled": False})
    assert status == 200
    assert [(m["id"], m["enabled"]) for m in updated["models"]] == [
        ("second", True),
        ("first", False),
    ]
    status, body = console.client.post(
        "/api/simulation", grid_payload(models=[{"model": "first", "mode": "automatic"}])
    )
    assert status == 400 and "未启用" in body["error"]

    status, updated = console.client.post("/api/settings", {"auto_sync": False})
    assert updated["auto_sync"] is False
    stored = json.loads(console.state.preferences.path.read_text())
    assert stored["disabled_models"] == ["first"]
    assert stored["database_auto_sync"] is False

    status, updated = console.client.post("/api/settings", {"parameter_order": ["Dst", "Kp", "AE"]})
    assert status == 200 and updated["parameter_order"] == ["Dst", "Kp", "AE"]
    stored_order = json.loads(console.state.preferences.path.read_text())
    assert stored_order["parameter_order"] == ["Dst", "Kp", "AE"]
    status, body = console.client.post("/api/settings", {"parameter_order": ["Dst", "Dst"]})
    assert status == 400 and "重复" in body["error"]
    status, body = console.client.post("/api/settings", {"parameter_order": ["unknown"]})
    assert status == 400 and "未知" in body["error"]

    new_root = tmp_path / "switched"
    status, bootstrap = console.client.post("/api/workspace", {"data_root": "switched"})
    assert status == 200, bootstrap
    assert bootstrap["data_root"] == str(new_root.resolve())
    assert console.state.preferences.data_root == new_root.resolve()
    assert json.loads(console.state.preferences.path.read_text())["data_root"] == "switched"

    monkeypatch.setenv("THERMODENSITY_DATA_ROOT", str(new_root))
    status, body = console.client.post("/api/workspace", {"data_root": str(tmp_path / "other")})
    assert status == 400 and "THERMODENSITY_DATA_ROOT" in body["error"]


def test_invalid_requests_are_rejected(console_factory: Callable[..., Console]) -> None:
    console = console_factory()
    status, body = console.client.post("/api/simulation", {"output": "global_grid"})
    assert status == 400
    status, body = console.client.post(
        "/api/browse", {"start": "bad", "end": "2025-01-02T00:00:00Z"}
    )
    assert status == 400 and "UTC" in body["error"]
    status, body = console.client.get("/api/map")
    assert status == 400 and "暂无地图" in body["error"]
    status, body = console.client.get("/api/results?page=comparison")
    assert status == 200 and body["kind"] is None
    assert body["analysis"] is None


def test_comparison_script_switches_difference_views_and_trims_long_text() -> None:
    """差值视图下拉框带 view 参数、失效时回退一次，超长溯源文本有上限。"""
    static = Path(__file__).resolve().parents[2] / "src/thermodensity/web/static"
    markup = (static / "index.html").read_text(encoding="utf-8")
    script = (static / "app.js").read_text(encoding="utf-8")

    for identifier in ("comparison-series-view", "comparison-section-view"):
        assert f'id="{identifier}"' in markup
    for identifier in (
        "comparison-series-a",
        "comparison-series-b",
        "comparison-series-swap",
        "comparison-series-quantity",
        "comparison-series-analysis",
        "comparison-section-a",
        "comparison-section-b",
        "comparison-section-swap",
        "comparison-section-quantity",
        "comparison-section-analysis",
    ):
        assert f'id="{identifier}"' in markup
    assert "绝对差、相对差或对数比视图" in markup

    loader = script.split("async function loadSeriesOrSectionImage", 1)[1].split(
        "async function loadComparisonSection()", 1
    )[0]
    assert 'params.set("view", requested)' in loader
    assert "config.params" in loader
    assert "fillViewSelect(config.select, data.views, data.view || requested)" in loader
    # 视图失效时退回叠加/分面重试一次，而不是把面板留在报错状态。
    assert "requested !== config.fallback" in loader
    assert "await loadSeriesOrSectionImage(config)" in loader
    # 时序比较把 A/B 与比较量一起提交，并在返回后同步下拉框与统计表。
    assert "quantity: S.compare.seriesQuantity" in script
    assert "syncSeriesPairSelects()" in script
    assert 'renderDeviationAnalysis("comparison-series", data.analysis)' in script
    # 剖面比较提交 A/B 与比较量的方式与时序一致，统计表也走同一个渲染函数。
    assert "a: S.compare.sectionA" in script
    assert "b: S.compare.sectionB" in script
    assert "quantity: S.compare.sectionQuantity" in script
    assert '$("comparison-section-quantity"), data.quantities' in script
    assert "syncSectionPairSelects()" in script
    assert 'renderDeviationAnalysis("comparison-section", data.analysis)' in script

    for fallback in ('fallback: "overlay"', 'fallback: "panels"'):
        assert fallback in script
    assert "seriesView:" in script and "sectionView:" in script

    # 溯源文本可能很大：截断并说明，不能让整块 JSON 直接进 DOM。
    assert "MAX_CODE_CHARS" in script
    assert "setCodeText(" in script
    for node in ("provenance-text", "history-details-text"):
        assert f'setCodeText($("{node}")' in script


def test_help_buttons_describe_hidden_text_without_submitting_the_form() -> None:
    markup = (
        Path(__file__).resolve().parents[2] / "src/thermodensity/web/static/index.html"
    ).read_text(encoding="utf-8")
    triggers = re.findall(r'<button\b[^>]*class="help-trigger"[^>]*>', markup)
    assert triggers and 'id="context-help" role="tooltip" hidden' in markup
    for trigger in triggers:
        assert 'type="button"' in trigger
        assert re.search(r'aria-label="[^"]+"', trigger)
        description = re.search(r'aria-describedby="([^"]+)"', trigger)
        assert description
        for identifier in description[1].split():
            assert markup.count(f'id="{identifier}"') == 1
            assert re.search(rf'<[^>]+id="{identifier}"[^>]*\bhidden\b', markup)


def test_simulation_panel_groups_inputs_and_keeps_strategy_visible() -> None:
    """Time, space, model and driver strategy are separate groups; strategy never folds."""
    static = Path(__file__).resolve().parents[2] / "src/thermodensity/web/static"
    markup = (static / "index.html").read_text(encoding="utf-8")

    assert markup.count('value="latitude_time"') == 1
    assert markup.count('value="longitude_time"') == 1
    for identifier in ("section-toolbar", "section-scale", "section-image"):
        assert f'id="{identifier}"' in markup

    def group(title: str, help_id: str) -> str:
        legend, fields = (
            markup.split(f"<legend>{title}", 1)[1].split("</fieldset>", 1)[0].split("</legend>", 1)
        )
        assert f'aria-describedby="{help_id}"' in legend
        assert f'id="{help_id}"' in fields
        return fields

    time_group = group("时间", "time-hint")
    for identifier in ("time", "series-end", "series-step"):
        assert f'id="{identifier}"' in time_group

    space_group = group("空间", "space-hint")
    for identifier in (
        "altitude",
        "resolution",
        "latitude",
        "longitude",
        "section-longitude",
        "section-latitude",
        "section-resolution",
    ):
        assert f'id="{identifier}"' in space_group
    assert "可选" in space_group
    assert "固定经度" in space_group and "固定纬度" in space_group

    model_group = group("模型与驱动模式", "models-help")
    assert 'id="model-rows"' in model_group
    assert 'id="manual-box"' in model_group
    assert 'id="density-manual-drivers"' in model_group
    assert 'id="manual-file"' not in model_group and ".json" not in model_group
    assert "可同时勾选多个模型" in model_group
    assert "最多两个模型" not in markup

    assert 'id="quality-box"' not in markup
    assert 'id="set-link"' not in markup
    strategy = markup.split('<section class="strategy"', 1)[1].split("</section>", 1)[0]
    assert "驱动参数策略" in strategy and "数据质量策略" in strategy
    assert "<details" not in strategy and "<summary" not in strategy
    for identifier in (
        "sync",
        "q-provisional",
        "q-unknown",
        "q-interpolated",
        "q-predicted",
    ):
        assert f'id="{identifier}"' in strategy
        assert re.search(rf'<input\b(?=[^>]*\bid="{identifier}")[^>]*\schecked(?=[\s>])', strategy)
    assert "驱动时间插值" not in strategy and "driver-interpolation" not in strategy


def test_simulation_script_keeps_payload_and_disables_irrelevant_fields() -> None:
    """Output switching disables unused fields; the submitted payload keeps its shape."""
    static = Path(__file__).resolve().parents[2] / "src/thermodensity/web/static"
    script = (static / "app.js").read_text(encoding="utf-8")
    visibility = script.split("function updateOutputVisibility()", 1)[1].split(
        "function updateManualVisibility()", 1
    )[0]
    assert "setFieldActive" in visibility
    for selector in (
        ".grid-only",
        ".point-only",
        ".time-range-only",
        ".section-only",
        ".latitude-time-only",
        ".longitude-time-only",
    ):
        assert f'querySelectorAll("{selector}")' in visibility

    payload = script.split("function simulationPayload()", 1)[1].split(
        "async function startSimulation", 1
    )[0]
    assert "output," in payload
    for key in (
        "time",
        "altitude_km",
        "resolution_deg",
        "models",
    ):
        assert f"{key}:" in payload
    assert "...window.ModelOptions.policy()" in payload
    policy = (static / "model-options.js").read_text()
    assert "synchronize:" in policy and "quality:" in policy
    assert "manual:" not in payload
    assert "payload.manual_files = await densityDrivers.ready()" in script
    assert "payload.series" in payload
    assert "payload.section" in payload
    assert "固定经度" in script and "固定纬度" in script
    assert "请选择至少一个模型" in script
    assert "一至两个模型" not in script
    assert "prepareSetWindows" not in script


def test_model_option_help_explains_daily_and_storm() -> None:
    """Each model option value documents what it is, when to use it and how it differs."""
    activity = MODEL_OPTION_HELP["nrlmsis21"]["geomagnetic_activity"]
    assert activity["default"] == "storm"
    assert "Manual" in activity["default_text"]
    assert set(activity["values"]) == {"daily", "storm", "storm_interp"}
    assert all(activity["values"].values())
    daily, storm = activity["values"]["daily"], activity["values"]["storm"]
    assert "日 Ap" in daily and "storm" in daily
    assert "3 小时" in storm and "daily" in storm and "60 小时" in storm
    interp = activity["values"]["storm_interp"]
    assert "storm" in interp and "time_linear" in interp
    assert "建模选择" in interp and "台阶" in interp


def test_mode_help_is_shared_and_model_notes_are_specific() -> None:
    """Shared mode text stays model-neutral; each model adds its own operation note."""
    automatic = MODE_HELP[DriverMode.AUTOMATIC]
    assert "NRLMSIS" not in automatic and "JB2008" not in automatic
    assert "DuckDB" in automatic
    expected = {
        "nrlmsis21": ("pymsis", "CelesTrak", "GFZ", "F10.7_81d"),
        "jb2008": ("SET", "SOLFSMY", "DTCFILE", "dTc"),
    }
    for model_id, terms in expected.items():
        notes = MODEL_MODE_NOTES[model_id]
        assert set(notes) == {"automatic", "database", "manual"}
        joined = " ".join(notes.values())
        assert all(term in joined for term in terms)


def test_simulation_script_renders_model_help_next_to_controls() -> None:
    """Mode and option help share an accessible trigger and refresh on change."""
    static = Path(__file__).resolve().parents[2] / "src/thermodensity/web/static"
    script = (static / "app.js").read_text(encoding="utf-8")
    assert "window.ModelOptions.render(" in script
    assert "window.ModelOptions.render(" in (static / "orbit.js").read_text()
    script = (static / "model-options.js").read_text()
    assert "mode_help" in script
    assert "mode_notes" in script
    assert "option_help" in script
    assert 'class="help-trigger"' in script
    assert "aria-describedby" in script
    assert "本模型：" in script
    assert 'get(name+"-help").textContent = text' in script
    assert 'addEventListener("change",sync)' in script


def test_navigation_has_seven_entries_and_nests_overview_in_settings() -> None:
    """总览与运行历史并入 Studio 设置，一级导航不再保留这两个旧入口。"""
    static = Path(__file__).resolve().parents[2] / "src/thermodensity/web/static"
    markup = (static / "index.html").read_text(encoding="utf-8")
    script = (static / "app.js").read_text(encoding="utf-8")

    nav = markup.split('<nav class="nav" id="nav">', 1)[1].split("</nav>", 1)[0]
    entries = re.findall(r'data-page="([^"]+)"[^>]*>([^<]+)</button>', nav)
    assert entries == [
        ("simulation", "密度模拟"),
        ("comparison", "多模型比较"),
        ("browse", "环境参数预览"),
        ("orbit", "轨道模拟"),
        ("models", "模型管理"),
        ("sync", "数据源管理"),
        ("results", "模拟结果管理"),
        ("settings", "Studio设置"),
    ]
    assert 'data-page="history"' not in markup
    assert 'data-page="overview"' not in markup
    # 每个导航项都有对应页面，且不残留没有入口的页面分区。
    assert sorted(re.findall(r'id="page-([a-z_]+)"', markup)) == sorted(page for page, _ in entries)

    settings = markup.split('id="page-settings"', 1)[1]
    assert re.findall(r'data-settings-tab="([^"]+)"', settings) == ["overview", "history"]
    assert settings.index('id="settings-pane-overview"') < settings.index(
        'id="settings-pane-history"'
    )
    assert 'id="overview-stored"' in settings
    assert 'id="history-table"' in settings

    assert 'if (page === "settings") showSettingsTab(' in script
    assert 'if (page === "history")' not in script
    assert 'if (page === "overview")' not in script
    assert 'if (target === "history") loadHistory();' in script


def test_workspace_paths_are_shown_in_studio_settings_not_the_title_bar() -> None:
    """数据根与日志目录属于 Studio 设置，标题栏只保留品牌、版本和退出。"""
    static = Path(__file__).resolve().parents[2] / "src/thermodensity/web/static"
    markup = (static / "index.html").read_text(encoding="utf-8")

    topbar = markup.split('<header class="topbar">', 1)[1].split("</header>", 1)[0]
    settings = markup.split('id="page-settings"', 1)[1].split("</section>", 1)[0]
    for identifier in ("data-root", "change-root", "log-dir"):
        assert f'id="{identifier}"' not in topbar
        assert f'id="{identifier}"' in settings
    assert 'class="panel workspace-settings"' in settings
    assert settings.index('id="data-root"') < settings.index('id="settings-pane-overview"')


def test_static_assets_reference_existing_elements() -> None:
    """Every element id used by the console script must exist in the markup."""
    static = Path(__file__).resolve().parents[2] / "src/thermodensity/web/static"
    markup = (static / "index.html").read_text(encoding="utf-8")
    script = (static / "app.js").read_text(encoding="utf-8")
    identifiers = set(re.findall(r'id="([^"]+)"', markup))
    referenced = set(re.findall(r'\$\("([A-Za-z0-9_-]+)"\)', script))
    assert referenced, "the console script does not look up any element"
    assert referenced - identifiers == set()
    # The globe panels are located through data attributes, so they need the
    # same guarantee: a renamed hook must not silently disable the overlays.
    hooks = {hook for hook in re.findall(r"\[(data-[a-z-]+)\]", script) if "globe" in hook}
    assert hooks, "the console script does not look up any globe data attribute"
    assert hooks - set(re.findall(r"(data-[a-z-]+)", markup)) == set()
    assert "fetch(" in script
    assert "/api/bootstrap" in script


def test_storm_interp_selects_linear_driver_interpolation(
    console_factory: Callable[..., Console],
) -> None:
    adapter = ExampleAdapter(
        "first",
        interpolations=(DriverInterpolation.STEP, DriverInterpolation.LINEAR),
        options={"geomagnetic_activity": ("daily", "storm", "storm_interp")},
    )
    console = console_factory(adapters=(adapter,))
    models = [
        {
            "model": "first",
            "mode": "automatic",
            "options": {"geomagnetic_activity": "storm_interp"},
        }
    ]

    status, job = console.client.post("/api/simulation", grid_payload(models=models))
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    record = finished["result"]["records"][0]
    assert record["request"]["driver_interpolation"] == "linear"
    assert record["request"]["model_options"] == {"geomagnetic_activity": "storm_interp"}
    assert console.state.grid.fields[0].request.driver_interpolation is (  # type: ignore[union-attr]
        DriverInterpolation.LINEAR
    )


def test_storm_interp_is_refused_without_a_capable_model_or_manual_drivers(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    models = [
        {
            "model": "first",
            "mode": "automatic",
            "options": {"geomagnetic_activity": "storm_interp"},
        }
    ]
    status, body = console.client.post("/api/simulation", grid_payload(models=models))
    assert status == 400 and "不支持驱动时间插值" in body["error"]

    capable = console_factory(
        adapters=[
            ExampleAdapter(
                "first",
                interpolations=(DriverInterpolation.STEP, DriverInterpolation.LINEAR),
                options={"geomagnetic_activity": ("daily", "storm", "storm_interp")},
            )
        ]
    )
    status, body = capable.client.post(
        "/api/simulation",
        grid_payload(
            models=[
                {
                    "model": "first",
                    "mode": "manual",
                    "options": {"geomagnetic_activity": "storm_interp"},
                }
            ],
            manual_files=[upload_flux(capable.client, [TIME])],
        ),
    )
    assert status == 400 and "Manual 模式不使用 storm_interp" in body["error"]
