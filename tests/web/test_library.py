"""Retained result groups and manual comparison selection."""

import base64
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import Console, ExampleAdapter, grid_payload, wait_job

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def image_bytes(payload: dict[str, Any]) -> bytes:
    return base64.b64decode(payload["image"].split(",", 1)[1])


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in text)


def run(console: Console, payload: dict[str, Any]) -> dict[str, Any]:
    status, job = console.client.post("/api/simulation", payload)
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    return finished


def library(console: Console, kind: str = "grid") -> dict[str, Any]:
    status, body = console.client.get(f"/api/library?kind={kind}")
    assert status == 200, body
    return body


def ref(entry: dict[str, Any], model_id: str) -> str:
    return f"{entry['id']}:{model_id}"


def test_each_kind_retains_at_least_five_groups(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    single = [{"model": "first", "mode": "database", "options": {}}]
    for index in range(9):
        moment = f"2025-01-{index + 1:02d}T12:00:00Z"
        result = run(console, grid_payload(models=single, time=moment))["result"]
        if index == 0:
            oldest = result

    grids = library(console, "grid")
    assert grids["retention"] >= 5
    assert len(grids["results"]) == grids["retention"]
    assert grids["results"][0]["label"].startswith("2025-01-09 12:00 UTC")
    assert grids["results"][0]["models"][0]["model_id"] == "first"
    assert grids["results"][0]["resolution_deg"] == 5
    assert "运行历史" in grids["note"]
    # Newest first, and older groups stay comparable within the window.
    assert grids["results"][-1]["label"].startswith("2025-01-02 12:00 UTC")

    expired = {
        "workspace_id": oldest["workspace_id"],
        "result_id": oldest["result_id"],
        "run_ids": oldest["fields"][0]["run_id"],
    }
    assert console.client.post("/api/results/select", expired)[0] == 409
    assert library(console)["current_id"] == grids["current_id"]

    for index in range(6):
        moment = f"2025-02-{index + 1:02d}T00:00:00Z"
        run(
            console,
            grid_payload(
                models=single,
                time=moment,
                output="time_series",
                series={
                    "end": f"2025-02-{index + 1:02d}T03:00:00Z",
                    "step_hours": 1,
                    "latitude": 10,
                    "longitude": 20,
                },
            ),
        )
    series = library(console, "series")
    assert len(series["results"]) == 6
    assert "→" in series["results"][0]["label"]
    assert series["results"][0]["samples"] == 4
    assert len(library(console, "grid")["results"]) == grids["retention"]
    reopened = console_factory(console.state.settings)
    generation = reopened.client.get("/api/bootstrap")[1]["workspace_id"]
    assert generation != grids["workspace_id"] == series["workspace_id"]
    assert library(reopened, "grid") == {**grids, "workspace_id": generation}
    assert library(reopened, "series") == {**series, "workspace_id": generation}

    status, body = console.client.get("/api/library?kind=unknown")
    assert status == 400 and "未知结果类型" in body["error"]


def test_grid_selection_and_download_require_matching_sources(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    client = console.client
    grid = run(console, grid_payload())["result"]
    runs = [field["run_id"] for field in grid["fields"]]
    assert len(runs) == 2
    selected = {
        "workspace_id": grid["workspace_id"],
        "result_id": grid["result_id"],
        "run_ids": ",".join(runs),
    }
    download = {
        "workspace_id": grid["workspace_id"],
        "kind": "grid",
        "result_ids": [grid["result_id"]],
        "run_ids": runs,
    }
    other = run(console, grid_payload(altitude_km=450))["result"]
    assert (
        client.post("/api/results/select", {**selected, "run_ids": ",".join(runs[::-1])})[0] == 409
    )
    assert client.post("/api/results/export", {**download, "run_ids": runs[::-1]})[0] == 409
    assert library(console)["current_id"] == other["result_id"]
    assert client.post("/api/results/select", selected) == (200, grid)
    assert client.post("/api/results/select", {"result_id": other["result_id"]}) == (200, other)

    root = console.state.settings.data_root
    for target in (root.with_name("other"), root):
        assert client.post("/api/workspace", {"data_root": str(target)})[0] == 200
    assert client.post("/api/results/select", selected)[0] == 409
    assert client.post("/api/results/export", download)[0] == 409
    assert library(console)["current_id"] == other["result_id"]
    assert client.post("/api/results/delete", {"result_ids": [grid["result_id"]]})[0] == 200
    selected["workspace_id"] = library(console)["workspace_id"]
    assert client.post("/api/results/select", selected)[0] == 409
    assert library(console)["current_id"] == other["result_id"]


def test_comparison_map_while_only_a_is_selected(console_factory: Callable[..., Console]) -> None:
    console = console_factory()
    run(console, grid_payload())
    entry = library(console)["results"][0]
    a = ref(entry, "second")
    status, view = console.client.get(f"/api/map?page=comparison&view=0&a={a}")
    assert status == 200, view
    assert view["selection"] == {"a": a, "b": ""}
    assert [axis["title"] for axis in view["axes"]] == ["second"]
    assert len(view["sample_run_ids"]) == 1
    assert [line for line in view["diagnostics"] if "结果组：" in line] == [
        f"second · 结果组：{entry['label']}"
    ]


def test_comparison_uses_manually_selected_groups(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    run(console, grid_payload(time="2025-01-01T12:00:00Z"))
    first = library(console)["results"][0]
    run(console, grid_payload(time="2025-01-02T12:00:00Z"))
    groups = library(console)["results"]
    second = groups[0]
    assert first["id"] != second["id"]

    status, default = console.client.get("/api/results?page=comparison")
    assert status == 200, default
    assert default["selection"] == {
        "a": ref(second, "first"),
        "b": ref(second, "second"),
    }
    assert {field["time_utc"] for field in default["fields"]} == {"2025-01-02T12:00:00+00:00"}
    assert [view["key"] for view in default["views"]] == [
        "both",
        "diff:absolute",
        "diff:relative",
        "diff:log10",
    ]

    # Two groups at different UTC times can be placed side by side, but the
    # difference formulas need identical time and altitude.
    selection = {"a": ref(first, "first"), "b": ref(second, "second")}
    status, mixed = console.client.get(
        f"/api/results?page=comparison&a={selection['a']}&b={selection['b']}"
    )
    assert status == 200, mixed
    assert mixed["aligned"] is False
    assert [view["key"] for view in mixed["views"]] == ["both"]
    assert any("结果组" in line for line in mixed["messages"])
    assert mixed["analysis"]["aligned"] is False
    assert mixed["analysis"]["rows"] == []
    assert any("不计算偏差" in line for line in mixed["analysis"]["messages"])
    status, view = console.client.get(
        f"/api/map?page=comparison&view=both&a={selection['a']}&b={selection['b']}"
    )
    assert status == 200, view
    titles = [axis["title"] for axis in view["axes"]]
    assert [title.splitlines()[0] for title in titles] == ["first", "second"]
    # Each panel keeps its own UTC and altitude, so the caption spells them out.
    assert "2025-01-01 12:00Z" in titles[0]
    assert "2025-01-02 12:00Z" in titles[1]
    # Point sampling keeps the deviation columns but leaves them undefined,
    # because a cross-group pair has no shared UTC or altitude.
    status, sample = console.client.post(
        "/api/sample", {"latitude": 0, "longitude": 30, "page": "comparison"}
    )
    assert status == 200, sample
    assert all(len(row) == 5 for row in sample["rows"])
    assert all(row[2] == "—" and row[3] == "—" for row in sample["rows"])
    assert "未对齐" in sample["message"]
    status, body = console.client.get(
        f"/api/map?page=comparison&view=diff:absolute&a={selection['a']}&b={selection['b']}"
    )
    assert status == 400 and "无法计算差值" in body["error"]

    # Same group, two models: the full difference family is available.
    status, aligned = console.client.get(
        f"/api/results?page=comparison&a={ref(first, 'first')}&b={ref(first, 'second')}"
    )
    assert status == 200 and aligned["aligned"] is True
    assert [item["key"] for item in aligned["views"]].count("both") == 1
    status, difference = console.client.get(
        f"/api/map?page=comparison&view=diff:absolute"
        f"&a={ref(first, 'first')}&b={ref(first, 'second')}"
    )
    assert status == 200, difference
    assert image_bytes(difference).startswith(PNG_SIGNATURE)
    status, sample = console.client.post("/api/sample", {"latitude": 0, "longitude": 30})
    assert status == 200 and len(sample["rows"]) == 2

    status, body = console.client.get("/api/results?page=comparison&a=grid-missing:first")
    assert status == 400 and "结果组不存在" in body["error"]
    status, body = console.client.get(
        f"/api/results?page=comparison&a={ref(first, 'first')}&b={ref(first, 'absent')}"
    )
    assert status == 400 and "不包含该模型" in body["error"]


def test_comparison_reports_per_model_deviations_against_b(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    run(console, grid_payload(time="2025-01-01T12:00:00Z"))
    entry = library(console)["results"][0]
    a, b = ref(entry, "first"), ref(entry, "second")

    status, body = console.client.get(f"/api/results?page=comparison&a={a}&b={b}")
    assert status == 200, body
    analysis = body["analysis"]
    assert analysis["aligned"] is True
    assert analysis["reference"]["role"] == "B"
    assert analysis["reference"]["model_id"] == "second"
    assert analysis["reference"]["model_name"] == "second"
    assert analysis["reference"]["run_id"]
    assert analysis["formula"] == {
        "absolute": "模型 − B",
        "relative": "100 × (模型 − B) / B",
    }
    assert [row["role"] for row in analysis["rows"]] == ["A", "B"]
    first, second = analysis["rows"]
    total = body["fields"][0]["shape"][0] * body["fields"][0]["shape"][1]
    assert first["total_points"] == total
    assert first["absolute_points"] == total
    assert first["relative_points"] == total
    # The synthetic adapter differs only by its flux term: A − B = -1e-15.
    assert first["absolute"]["mean"] == pytest.approx(-1e-15)
    assert first["absolute"]["mean_absolute"] == pytest.approx(1e-15)
    assert first["absolute"]["maximum_absolute"] == pytest.approx(1e-15)
    assert first["relative_percent"]["mean"] < 0
    assert first["relative_percent"]["mean_absolute"] > 0
    assert first["is_reference"] is False
    # B is the reference row, so its deviation from itself is exactly zero.
    assert second["is_reference"] is True
    assert second["absolute"]["mean"] == pytest.approx(0.0)
    assert second["absolute"]["maximum_absolute"] == pytest.approx(0.0)
    assert second["relative_percent"]["maximum_absolute"] == pytest.approx(0.0)
    assert "参照模型 · second" in "\n".join(analysis["messages"])

    status, view = console.client.get(f"/api/map?page=comparison&view=both&a={a}&b={b}")
    assert status == 200, view
    status, sample = console.client.post(
        "/api/sample", {"latitude": 0, "longitude": 30, "page": "comparison"}
    )
    assert status == 200, sample
    assert len(sample["rows"]) == 2
    assert all(len(row) == 5 for row in sample["rows"])
    assert sample["rows"][0][2] == "-1.000000e-15"
    assert sample["rows"][0][3] == "-0.0995"
    assert sample["rows"][1][2] == "+0.000000e+00"
    assert sample["rows"][1][3] == "+0.0000"
    assert "偏差参照 · second" in sample["message"]


def test_comparison_markup_lists_deviation_columns() -> None:
    static = Path(__file__).resolve().parents[2] / "src/thermodensity/web/static"
    markup = (static / "index.html").read_text(encoding="utf-8")
    table = markup.split('id="comparison-table"', 1)[1].split("</table>", 1)[0]
    assert "绝对偏差 kg/m³" in table
    assert "相对偏差 %" in table
    assert 'id="comparison-analysis"' in markup
    assert 'id="comparison-analysis-table"' in markup


def test_comparison_rejects_mismatched_grids(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    single = [{"model": "first", "mode": "database", "options": {}}]
    run(console, grid_payload(models=single, resolution_deg=5))
    fine = library(console)["results"][0]
    run(console, grid_payload(models=single, resolution_deg=2))
    coarse = library(console)["results"][0]

    status, body = console.client.get(
        f"/api/results?page=comparison&a={ref(fine, 'first')}&b={ref(coarse, 'first')}"
    )
    assert status == 400 and "相同的网格" in body["error"]


def test_series_comparison_overlays_retained_groups(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    entries = []
    for index in range(5):
        hour = 12 + index
        run(
            console,
            grid_payload(
                output="time_series",
                time=f"2025-01-01T{hour:02d}:00:00Z",
                models=[{"model": "first", "mode": "database", "options": {}}],
                series={
                    "end": f"2025-01-01T{hour + 2:02d}:00:00Z",
                    "step_hours": 1,
                    "latitude": 10,
                    "longitude": 20,
                },
            ),
        )
        entries.append(library(console, "series")["results"][0])
    assert len(entries) == 5

    selected = entries[1:3]
    query = ",".join(item["id"] for item in selected)
    status, view = console.client.get(f"/api/series?scale=log&results={query}")
    assert status == 200, view
    assert view["mode"] == "compare"
    assert view["curves"] == 2
    assert len(view["groups"]) == 2
    assert image_bytes(view).startswith(PNG_SIGNATURE)
    assert "未插值对齐" in "\n".join(view["diagnostics"])

    status, too_many = console.client.get(
        "/api/series?results=" + ",".join(item["id"] for item in entries)
    )
    assert status == 400 and "最多选择 4 组" in too_many["error"]
    status, unknown = console.client.get("/api/series?results=series-missing")
    assert status == 400 and "结果组不存在" in unknown["error"]


def test_section_comparison_uses_one_panel_per_group(
    console_factory: Callable[..., Console],
) -> None:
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
    run(console, payload)
    run(console, payload)  # identical settings, a second retained group
    groups = library(console, "section")["results"]
    assert len(groups) == 2

    status, view = console.client.get(
        f"/api/section?scale=log10&results={groups[0]['id']},{groups[1]['id']}"
    )
    assert status == 200, view
    selection = view["selection"]
    assert selection["results"] == [groups[0]["id"], groups[1]["id"]]
    # 未指定 A/B 时给出可用的默认一对，引用格式与时序一致。
    assert selection["a"] == f"{groups[0]['id']}:first"
    assert selection["b"] == f"{groups[1]['id']}:first"
    assert view["titles"] and len(view["titles"]) == 2
    assert [title.splitlines()[0] for title in view["titles"]] == ["first (A)", "first (B)"]
    assert "first (A) − first (B)" in view["views"][1]["label"]
    assert [row["label"] for row in view["analysis"]["rows"]] == ["first (A)", "first (B)"]
    # 分面标题进 PNG：matplotlib 默认字体没有中文字形，只放拉丁字符。
    assert "121.47°E latitude section" in view["titles"][0]
    assert not any(_has_cjk(title) for title in view["titles"])
    assert image_bytes(view).startswith(PNG_SIGNATURE)

    # Select the second model in the older group as A. The left panel must plot
    # that field, not merely relabel the first field of the newer group.
    status, picked = console.client.get(
        f"/api/section?results={groups[0]['id']},{groups[1]['id']}"
        f"&a={ref(groups[1], 'second')}&b={ref(groups[0], 'first')}"
    )
    assert status == 200, picked
    assert [title.splitlines()[0] for title in picked["titles"]] == ["second", "first"]
    assert picked["diagnostics"][1].startswith("second ·")

    other = grid_payload(
        output="latitude_time",
        section={
            "end": "2025-01-01T15:00:00Z",
            "step_hours": 1,
            "fixed": -60.0,
            "resolution_deg": 5,
        },
    )
    run(console, other)
    third = library(console, "section")["results"][0]
    status, body = console.client.get(f"/api/section?results={groups[0]['id']},{third['id']}")
    assert status == 400 and "剖面无法比较" in body["error"]


def test_library_is_cleared_with_the_data_root(
    console_factory: Callable[..., Console], tmp_path: Path
) -> None:
    console = console_factory()
    run(console, grid_payload(models=[{"model": "first", "mode": "database", "options": {}}]))
    original = library(console)["results"]
    assert original
    root = console.state.settings.data_root

    status, _bootstrap = console.client.post(
        "/api/workspace", {"data_root": str(tmp_path / "another-root")}
    )
    assert status == 200
    assert library(console)["results"] == []
    status, bootstrap = console.client.post("/api/workspace", {"data_root": str(root)})
    assert status == 200 and bootstrap["log_dir"] == str(root / "logs")
    assert library(console)["results"] == original


def test_globe_marks_each_density_sphere_with_its_own_model(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory(adapters=(ExampleAdapter("first"), ExampleAdapter("second")))
    run(console, grid_payload())
    status, view = console.client.get("/api/globe?page=grid&view=both")
    assert status == 200, view
    assert len(view["textures"]) == 2
    assert [item["model"] for item in view["textures"]] == ["first", "second"]

    status, difference = console.client.get("/api/globe?page=grid&view=diff:absolute")
    assert status == 200, difference
    assert difference["kind"] == "difference"
    assert len(difference["textures"]) == 1
    assert difference["difference"]["formula"] == "A − B"
    assert difference["label"] == "first − second [kg m-3]"
    assert difference["textures"][0]["model"] == "first − second"


def _series_payload(altitude: int = 400) -> dict[str, Any]:
    return grid_payload(
        output="time_series",
        altitude_km=altitude,
        series={
            "end": "2025-01-01T15:00:00Z",
            "step_hours": 1,
            "latitude": 10,
            "longitude": 20,
        },
    )


def _section_payload() -> dict[str, Any]:
    return grid_payload(
        output="latitude_time",
        section={
            "end": "2025-01-01T15:00:00Z",
            "step_hours": 1,
            "fixed": 120,
            "resolution_deg": 5,
        },
    )


def test_reopen_density_groups(console_factory: Callable[..., Console]) -> None:
    first = console_factory()
    run(first, grid_payload())
    run(first, _series_payload())
    run(first, _section_payload())
    reopened = console_factory(first.state.settings)
    for kind in ("grid", "series", "section"):
        assert library(reopened, kind)["results"] == library(first, kind)["results"]
        original = first.state.library.entries(kind)[0].outcome
        restored = reopened.state.library.entries(kind)[0].outcome
        for a, b in zip(original.fields, restored.fields, strict=True):
            assert (a.density_kg_m3 == b.density_kg_m3).all()
        if kind != "grid":
            assert restored.drivers
            assert (original.drivers[0].values == restored.drivers[0].values).all()
    assert reopened.state.last_output == "section"
    key = library(first, "series")["results"][0]["models"][0]["run_id"]
    status, job = reopened.client.post("/api/history/open", {"run_ids": [key]})
    assert status == 202
    assert wait_job(reopened.client, job["id"])["result"]["kind"] == "series"


def test_restart_defers_sample_drivers_and_reads_grid_records_once(
    console_factory: Callable[..., Console], monkeypatch: pytest.MonkeyPatch
) -> None:
    from thermodensity.services.history_service import HistoryService

    first = console_factory()
    run(first, _section_payload())
    listing = library(first, "section")
    expected = first.client.get("/api/results?page=section")
    drivers = first.client.get("/api/perturbation/inputs")
    run(first, grid_payload())
    grid_ids = [m["run_id"] for m in library(first)["results"][0]["models"]]
    calls: list[str] = []
    original = HistoryService.details

    def track(self: HistoryService, run_id: str) -> dict[str, Any]:
        calls.append(run_id)
        return original(self, run_id)

    monkeypatch.setattr(HistoryService, "details", track)
    reopened = console_factory(first.state.settings)
    assert reopened.client.get("/api/results?page=simulation")[1]["kind"] == "grid"
    generation = reopened.client.get("/api/bootstrap")[1]["workspace_id"]
    assert generation != listing["workspace_id"]
    assert library(reopened, "section") == {**listing, "workspace_id": generation}
    for _, body in (expected, drivers):
        assert body["workspace_id"] == listing["workspace_id"]
        body["workspace_id"] = generation
    assert calls == grid_ids
    key = listing["current_id"]
    ids = [m["run_id"] for m in listing["results"][0]["models"]]
    assert reopened.client.post("/api/results/delete", {"result_ids": [key]})[0] == 200
    assert reopened.client.post("/api/results/restore", {"kind": "model", "run_ids": ids})[0] == 200
    assert calls == grid_ids
    assert reopened.client.post("/api/results/select", {"result_id": key}) == expected
    assert reopened.client.get("/api/perturbation/inputs") == drivers
    assert reopened.client.get("/api/results?page=section") == expected
    assert calls == grid_ids + ids


def test_changed_sample_history_cannot_replace_current_selection(
    console_factory: Callable[..., Console],
) -> None:
    from thermodensity.data.database.schema import transaction

    first = console_factory()
    run(first, _series_payload())
    run(first, grid_payload())
    reopened = console_factory(first.state.settings)
    saved = library(reopened, "series")["results"][0]
    with transaction(first.state.settings.database_path) as connection:
        connection.execute(
            "UPDATE model_runs SET input_hash='changed' WHERE run_id=?",
            [saved["models"][0]["run_id"]],
        )
    status, error = reopened.client.post("/api/results/select", {"result_id": saved["id"]})
    assert status == 400 and "校验失败" in error["error"]
    assert reopened.client.get("/api/results?page=simulation")[1]["kind"] == "grid"


def test_damaged_latest_drivers_fall_back_without_replacing_healthy_group(
    console_factory: Callable[..., Console],
) -> None:
    from thermodensity.data.database.schema import transaction

    first = console_factory()
    run(first, grid_payload())
    run(first, _series_payload())
    key = library(first, "series")["results"][0]["models"][0]["run_id"]
    with transaction(first.state.settings.database_path) as connection:
        connection.execute(
            """UPDATE model_run_inputs SET driver_time_tags='["bad timestamp"]' WHERE run_id=?""",
            [key],
        )
    reopened = console_factory(first.state.settings)
    assert reopened.client.get("/api/results?page=simulation")[1]["kind"] == "grid"
    assert not library(reopened, "series")["results"]
    status, job = reopened.client.post("/api/history/open", {"run_ids": [key]})
    assert status == 202
    assert wait_job(reopened.client, job["id"])["status"] == "failed"
    assert not library(reopened, "series")["results"]
    assert reopened.state.last_output == "grid"


def test_restart_rejects_invalid_sample_outputs_before_listing(
    console_factory: Callable[..., Console],
) -> None:
    from thermodensity.data.database.schema import transaction

    first = console_factory()
    for altitude in (400, 410):
        run(first, _series_payload(altitude))
    damaged, good = library(first, "series")["results"]
    with transaction(first.state.settings.database_path) as connection:
        connection.execute(
            "UPDATE density_results SET outputs=(SELECT outputs FROM density_results "
            "WHERE run_id=?) WHERE run_id=?",
            [good["models"][0]["run_id"], damaged["models"][1]["run_id"]],
        )
    reopened = console_factory(first.state.settings)
    assert library(reopened, "series")["results"] == [good]
    assert reopened.client.get("/api/results?page=simulation")[1]["kind"] == "series"


def test_enabled_models_first(console_factory: Callable[..., Console]) -> None:
    console = console_factory()
    console.state.preferences.set_enabled("models", "first", False)
    assert [m["id"] for m in console.state.bootstrap()["models"]] == ["second", "first"]


def test_trash_and_restore_after_restart(console_factory: Callable[..., Console]) -> None:
    first = console_factory()
    run(first, grid_payload())
    entry = library(first)["results"][0]
    ids = [model["run_id"] for model in entry["models"]]
    assert first.client.post("/api/results/delete", {"result_ids": [entry["id"]]})[0] == 200
    reopened = console_factory(first.state.settings)
    assert not library(reopened)["results"]
    assert reopened.client.post("/api/results/restore", {"kind": "model", "run_ids": ids})[0] == 200
    assert library(reopened)["results"] == [entry]


def test_upgrade_recovers_grid_groups(console_factory: Callable[..., Console]) -> None:
    from thermodensity.data.database.schema import transaction

    console = console_factory()
    run(console, grid_payload())
    expected = library(console)["results"][0]
    with transaction(console.state.settings.database_path) as connection:
        connection.execute("DROP TABLE density_results")
        connection.execute("DELETE FROM schema_migrations WHERE version=10")
    reopened = console_factory(console.state.settings)
    groups = library(reopened)["results"]
    assert len(groups) == 1 and groups[0]["models"] == expected["models"]


@pytest.mark.parametrize("hour", (12, 13))
def test_sampling_binds_to_displayed_runs_and_rejects_expired_results(
    console_factory: Callable[..., Console],
    hour: int,
) -> None:
    console = console_factory()
    client = console.client
    run(console, grid_payload())
    first = library(console)["results"][0]
    run(console, grid_payload(altitude_km=500, time=f"2025-01-01T{hour}:00:00Z"))
    second = library(console)["results"][0]
    status, flat = client.get(f"/api/map?page=simulation&result_id={first['id']}&view=0")
    assert status == 200
    status, globe = client.get(f"/api/globe?page=simulation&result_id={second['id']}&view=1")
    assert status == 200
    point = {"latitude": 0, "longitude": 30, "page": "simulation"}
    # Legacy calls follow the latest view, including the globe.
    assert client.post("/api/sample", point)[1]["rows"][0][0] == "second"
    # A delayed query in the flat tab must still resolve its own earlier image.
    for view, model, height in ((flat, "first", "400 km"), (globe, "second", "500 km")):
        assert len(view["sample_run_ids"]) == 1
        status, sample = client.post(
            "/api/sample", {**point, "sample_run_ids": view["sample_run_ids"]}
        )
        assert status == 200
        assert sample["sample_run_ids"] == view["sample_run_ids"]
        assert [row[0] for row in sample["rows"]] == [model]
        assert height in sample["message"]

    pair = f"a={ref(second, 'second')}&b={ref(second, 'first')}"
    status, diff = client.get(f"/api/globe?page=comparison&view=diff:absolute&{pair}")
    assert status == 200
    mixed_pair = f"a={ref(first, 'first')}&b={ref(second, 'first')}"
    status, mixed = client.get(f"/api/map?page=comparison&view=both&{mixed_pair}")
    assert status == 200
    status, spheres = client.get(f"/api/globe?page=comparison&view=both&{mixed_pair}")
    assert status == 200
    assert "400 km" in spheres["captions"][0] and "500 km" in spheres["captions"][1]
    assert [t["annotations"]["meridians"][5]["time"] for t in spheres["textures"]] == [
        "12:00",
        f"{hour}:00",
    ]
    point["page"] = "comparison"
    for view in (mixed, diff):
        status, sample = client.post(
            "/api/sample", {**point, "sample_run_ids": view["sample_run_ids"]}
        )
        assert status == 200
        if view is mixed:
            assert "400 km" in sample["rows"][0][0]
            assert "500 km" in sample["rows"][1][0]
            assert "未对齐" in sample["message"]
        else:
            assert [row[0] for row in sample["rows"]] == ["second", "first"]
            assert sample["rows"][0][2] == "+1.000000e-15"
    assert client.post("/api/results/delete", {"result_ids": [first["id"]]})[0] == 200
    for ids in (mixed["sample_run_ids"], flat["sample_run_ids"], [], None, ["unknown"]):
        assert client.post("/api/sample", {**point, "sample_run_ids": ids})[0] == 400
    assert client.post("/api/sample", {**point, "run_id": flat["sample_run_ids"][0]})[0] == 400
    for route in ("map", "globe"):
        assert client.get(f"/api/{route}?page=simulation&result_id={first['id']}&view=1")[0] == 400
        assert client.get(f"/api/{route}?page=comparison&view=both&{mixed_pair}")[0] == 400
