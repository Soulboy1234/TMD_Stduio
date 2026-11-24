"""HTTP-level coverage of the local console workflows."""

import base64
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from conftest import TIME, Console, ExampleAdapter, grid_payload, mock_http, wait_job

from thermodensity.core.config import AppSettings
from thermodensity.core.schemas import DriverMode
from thermodensity.data.types import TimeWindow, parse_utc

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

    status, bootstrap = console.client.get("/api/bootstrap")
    assert status == 200
    assert bootstrap["version"] == "1.2.0"
    assert bootstrap["data_root"] == str(console.state.settings.data_root)
    assert [model["id"] for model in bootstrap["models"]][:2] == ["first", "second"]
    assert bootstrap["defaults"]["resolution_deg"] == 2
    assert {field["name"] for field in bootstrap["fields"]} >= {"Dst", "AE", "Kp"}

    status, body = console.client.get("/api/missing")
    assert status == 404 and "不存在" in body["error"]
    status, body = console.client.get("/api/bootstrap", headers={"Host": "evil.example"})
    assert status == 403
    status, body = console.client.get("/static/%2e%2e/state.py")
    assert status == 404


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

    status, single = console.client.get("/api/map?page=grid&view=1")
    assert [axis["title"] for axis in single["axes"]] == ["second"]

    status, comparison = console.client.get("/api/results?page=comparison")
    assert status == 200
    assert [item["key"] for item in comparison["views"]][0] == "both"
    assert len([item for item in comparison["views"] if item["key"].startswith("diff:")]) == 3

    for key in ("absolute", "relative", "log10"):
        status, difference = console.client.get(f"/api/map?page=comparison&view=diff:{key}")
        assert status == 200
        assert difference["axes"]
        assert "屏蔽 0 点" in "\n".join(difference["diagnostics"])
        assert image_bytes(difference).startswith(PNG_SIGNATURE)

    status, body = console.client.get("/api/map?page=grid&view=0&min=1&max=0")
    assert status == 400 and "色标" in body["error"]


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
    assert len(finished["result"]["records"][0]["request"]["time_utc"]) == 4

    status, view = console.client.get("/api/series?scale=log")
    assert status == 200
    assert image_bytes(view).startswith(PNG_SIGNATURE)
    assert "4 个 UTC 采样点" in "\n".join(view["diagnostics"])

    status, results = console.client.get("/api/results?page=simulation")
    assert results["kind"] == "series"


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

    manual = {"first": {"flux": {"values": 10, "unit": "K", "time_tags": TIME}}}
    payload = grid_payload(
        models=[{"model": "first", "mode": "manual"}],
        manual={"filename": "drives.json", "content": json.dumps(manual)},
    )
    status, body = console.client.post("/api/manual/preview", payload)
    assert status == 400 and "flux" in body["error"]

    manual["first"]["flux"]["unit"] = "sfu"
    payload["manual"] = {"filename": "drives.json", "content": json.dumps(manual)}
    status, preview = console.client.post("/api/manual/preview", payload)
    assert status == 200
    assert preview["models"] == ["first"]
    assert "sfu" in preview["preview"]
    saved = list((console.state.settings.data_root / "raw" / "manual").glob("*drives.json"))
    assert saved and saved[0].is_file()

    status, job = console.client.post("/api/simulation", payload)
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished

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
    assert image_bytes(failed["result"]).startswith(PNG_SIGNATURE)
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

    output = tmp_path / "observations.csv"
    status, job = console.client.post("/api/browse/export", {"path": str(output)})
    assert status == 202
    exported = wait_job(console.client, job["id"])
    assert exported["status"] == "completed"
    assert output.is_file() and "gfz" in output.read_text()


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
    assert status == 200 and updated["models"][0]["enabled"] is False
    status, body = console.client.post(
        "/api/simulation", grid_payload(models=[{"model": "first", "mode": "automatic"}])
    )
    assert status == 400 and "未启用" in body["error"]

    status, updated = console.client.post("/api/settings", {"auto_sync": False})
    assert updated["auto_sync"] is False
    stored = json.loads(console.state.preferences.path.read_text())
    assert stored["disabled_models"] == ["first"]
    assert stored["database_auto_sync"] is False

    new_root = tmp_path / "switched"
    status, bootstrap = console.client.post("/api/workspace", {"data_root": str(new_root)})
    assert status == 200, bootstrap
    assert bootstrap["data_root"] == str(new_root.resolve())
    assert console.state.preferences.data_root == new_root.resolve()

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


def test_static_assets_reference_existing_elements() -> None:
    """Every element id used by the console script must exist in the markup."""
    static = Path(__file__).resolve().parents[2] / "src/thermodensity/web/static"
    markup = (static / "index.html").read_text(encoding="utf-8")
    script = (static / "app.js").read_text(encoding="utf-8")
    identifiers = set(re.findall(r'id="([^"]+)"', markup))
    referenced = set(re.findall(r'\$\("([A-Za-z0-9_-]+)"\)', script))
    assert referenced, "the console script does not look up any element"
    assert referenced - identifiers == set()
    assert "fetch(" in script
    assert "/api/bootstrap" in script
