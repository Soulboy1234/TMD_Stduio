"""Offline HTTP and rendering contracts using the console's synthetic adapters."""

from dataclasses import dataclass
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import quote
from zipfile import ZipFile

import httpx
import numpy as np
import pytest
from conftest import TIME, grid_payload, wait_job

from thermodensity.web import library, preferences, render, server
from thermodensity.web.state import ApiError, _deviation_notes, _deviation_text


def test_deviations_explain_masking_without_inventing_relative_values():
    assert "留空" in _deviation_notes({})[0]
    assert "没有可配对" in _deviation_notes({"total_points": 3})[0]
    row = dict(
        total_points=4,
        absolute_points=3,
        relative_points=1,
        excluded=dict(negative_density=1, zero_reference=1, nonfinite_relative=1),
    )
    absolute, relative = _deviation_notes(row)
    assert "负密度" in absolute and "屏蔽 1 点" in absolute
    assert all(label in relative for label in ("B = 0", "百分比溢出", "少 2 点"))
    row.update(relative_points=0, excluded={"nonfinite_relative": 3})
    assert "百分比溢出" in _deviation_notes(row)[-1]
    assert _deviation_text(np.inf) == _deviation_text(None) == "—"


def test_invalid_selections_cannot_launch_jobs_or_delete_results(console_factory):
    state = console_factory().state
    for method, value, reason in (
        (state.cancel_job, "missing", "找不到"),
        (state.manage_results, {"run_ids": "one"}, "请选择结果"),
        (state.manage_results, {"result_ids": ["missing"]}, "不存在"),
        (state.start_result_download, {}, "没有可下载"),
        (state.start_result_download, {"source": "browse"}, "环境记录"),
        (state.start_result_download, {"result_ids": ["missing"]}, "不存在"),
        (state._parse_result_ref, "missing:", "引用"),
        (state.history, {"offset": "-1"}, "偏移量"),
        (state.select_runs, [], "运行记录"),
        (state.select_runs, ["1", "2", "3"], "运行记录"),
        (state.start_export, {}, "暂无"),
        (state.start_browse_export, {}, "本地记录"),
        (state.map_payload, {"page": "comparison"}, "全球模拟"),
        (state.globe_payload, {"page": "comparison"}, "全球模拟"),
        (state.sample, {}, "可采样"),
        (state.series_payload, {}, "暂无"),
        (state.section_payload, {}, "暂无"),
        (state.series_payload, {"scale": "sqrt"}, "纵轴"),
        (state.section_payload, {"scale": "sqrt"}, "色标"),
        (state.series_payload, {"quantity": "wind"}, "未知"),
        (state.section_payload, {"quantity": "wind"}, "未知"),
        (state.update_settings, {"parameter_order": [1]}, "字符串"),
        (state.set_root, {"data_root": " "}, "数据根"),
    ):
        with pytest.raises(ApiError, match=reason):
            method(value)
    with pytest.raises(ApiError, match="必须确认"):
        state.manage_results({"run_ids": ["one"]}, purge=True)
    with pytest.raises(ApiError, match="只用于"):
        state.manage_results({"result_ids": ["one"]}, restore=True)
    assert state._series_payload()["fields"] == []
    assert state._section_payload()["axis"] is None
    assert state.job_view(None) is None


def test_invalid_model_inputs_and_manual_file_name(console_factory):
    state = console_factory().state
    model = {"model": "first", "mode": "database"}
    for entries, message in (
        (["first"], "格式"),
        ([{"model": "other"}], "未知"),
        ([dict(model, mode="guess")], "无效"),
        ([model, model], "一次"),
    ):
        with pytest.raises(ApiError, match=message):
            state._selected_models({"models": entries})
    with pytest.raises(ApiError, match="Manual"):
        state._selected_models({"models": [model]}, manual_only=True)
    assert state._quality({"quality": None}).allow_provisional
    with pytest.raises(ApiError, match="缺少"):
        state._series_requests({})
    with pytest.raises(ApiError):
        state._series_requests({"series": {"end": "yesterday"}})
    with pytest.raises(ApiError, match="参数无效"):
        state._section_requests({"section": {"end": TIME, "step_hours": "bad"}}, "latitude_time")
    with pytest.raises(ApiError):
        state.preview_manual({})
    with pytest.raises(ApiError, match="CSV"):
        state.preview_manual(grid_payload(models=[dict(model="first", mode="manual")]))
    with pytest.raises(ApiError, match="CSV"):
        state._manual_documents({"manual": {"content": " "}}, [])
    item = state.manual_files.chunk(
        {"filename": "../input.csv", "offset": 0, "total": 1, "content_base64": "YQ=="}
    )
    assert item["filename"] == "input.csv"
    assert not (state.settings.data_root / "raw" / "manual").exists()


def test_sync_jobs_windows_and_invalid_requests_are_offline(console_factory):
    console = console_factory()
    state = console.state
    product = state.workspace.data.products[0]
    args = dict(source=product.source, product_id=product.product_id)
    with pytest.raises(ApiError, match="找不到产品"):
        state.start_sync({})
    with pytest.raises(ApiError, match="UTC 区间"):
        state.start_sync(args)
    with pytest.raises(ApiError, match="未知同步模式"):
        state.start_sync(
            dict(args, start="2025-01-01T00:00:00Z", end="2025-01-02T00:00:00Z", mode="bad")
        )
    assert console.client.get("/api/sync/jobs")[0] == 200
    assert console.client.post("/api/sync/windows", {"time": "bad"})[0] == 400
    status, body = console.client.post("/api/sync/windows", {"time": TIME})
    assert status == 200 and body["windows"]
    assert all(row["start"] < row["end"] for row in body["windows"])


def test_console_rejects_malformed_payload_and_recovers(console_factory, monkeypatch):
    console = console_factory()
    with httpx.Client(base_url=console.client.base, trust_env=False) as client:
        assert client.get("/favicon.ico").status_code == 204
        for raw in (b"[]", b"{", b"\xff"):
            response = client.post("/api/settings", content=raw)
            assert response.status_code == 400 and "JSON" in response.json()["error"]
        monkeypatch.setattr(server, "MAX_BODY_BYTES", 4)
        oversize = client.post("/api/settings", content=b"12345")
        assert oversize.status_code == 413 and oversize.headers["connection"] == "close"
        assert client.get("/api/bootstrap").status_code == 200
        monkeypatch.setattr(console.state, "overview", Mock(side_effect=RuntimeError("fixture")))
        assert client.get("/api/overview").status_code == 500
        assert client.get("/api/bootstrap").status_code == 200


def test_orbit_http_preview_and_streamed_zip(console_factory, orbit_request, tmp_path, monkeypatch):
    console = console_factory()
    client = console.client
    assert client.get("/api/orbit/missing")[0] == client.post("/api/orbit/missing", {})[0] == 400
    status, duration = client.post(
        "/api/orbit/duration", dict(epoch="2024-01-31T00:00:00Z", value=1, unit="months")
    )
    assert status == 200 and duration["end"].startswith("2024-02-29")
    status, job = client.post("/api/orbit/preview", orbit_request.model_dump(mode="json"))
    assert status == 202
    finished = wait_job(client, job["id"])
    assert finished["status"] == "completed" and finished["result"]
    archive = tmp_path / "轨道 fixture.zip"
    with ZipFile(archive, "w") as z:
        z.writestr("fixture.txt", "synthetic")
    download = Mock(return_value=archive)
    monkeypatch.setattr(console.state.workspace.orbit, "download", download)
    with httpx.Client(base_url=client.base, trust_env=False) as http:
        response = http.get("/api/orbit/download?run_id=one&export_id=two")
    download.assert_called_once_with("one", "two")
    assert response.headers["content-type"] == "application/zip"
    assert quote(archive.name) in response.headers["content-disposition"]
    assert response.content == archive.read_bytes()


def test_map_and_export_reject_inconsistent_selection(console_factory):
    console = console_factory()
    state = console.state
    _, job = console.client.post("/api/simulation", grid_payload())
    assert wait_job(console.client, job["id"])["status"] == "completed"
    for method, args, message in (
        (state.map_payload, {"view": "2"}, "未知视图"),
        (state.globe_payload, {"view": "diff:bad"}, "未知差值"),
        (state.globe_payload, {"view": "3"}, "未知球面"),
        (state.globe_payload, {"scale": "sqrt"}, "色标"),
        (state.start_export, {"limits": [1, 0]}, "手动色标"),
        (state.start_result_download, {"kind": "grid", "pair": ["one"]}, "选择无效"),
    ):
        with pytest.raises(ApiError, match=message):
            method(args)
    request = state.grid.request(0)
    fields = state.grid.fields
    for view, selection, message in (
        ("0", [], "没有"),
        ("both", fields[:1], "并列"),
        ("diff:bad", fields[:1], "需要两个"),
        ("diff:bad", fields, "未知差值"),
        ("bad", fields, "未知视图"),
        ("-1", fields, "未知视图"),
    ):
        with pytest.raises(ValueError, match=message):
            render.map_view(
                request,
                selection,
                view=view,
                scale="linear",
                projection="plate_carree",
                limits=None,
                page="grid",
            )
    for sequence in (fields[:1], fields[::-1]):
        with pytest.raises(ValueError, match="同.*模型"):
            render._difference_pairs(fields, sequence, key=render.DIFFERENCE_KEYS[0])
    with pytest.raises(ValueError, match="没有"):
        render.globe_compare_view(request, [], scale="linear", limits=None)


@pytest.mark.parametrize(
    "view,kwargs",
    [
        (render.series_view, dict(scale="linear")),
        (render.series_compare_view, dict(scale="log")),
        (render.series_perturbation_view, {}),
        (render.section_perturbation_view, dict(axis="latitude")),
        (render.section_view, dict(axis="latitude", scale="linear")),
    ],
)
def test_empty_series_are_not_plotted(view, kwargs):
    with pytest.raises(ValueError, match="没有"):
        view([], **kwargs)


def test_library_rejects_empty_duplicate_or_unknown_groups():
    with pytest.raises(ValueError, match="至少"):
        library.ResultLibrary(4)
    groups = library.ResultLibrary()
    assert groups.select("grid", []) == ()
    with pytest.raises(ValueError, match="只能选择一次"):
        groups.select("grid", ["a", "a"])
    empty = SimpleNamespace(listing_fields=[], records=[])
    with pytest.raises(ValueError, match="未知"):
        groups.add("other", empty)
    with pytest.raises(ValueError, match="空结果"):
        groups.add("grid", empty)
    assert library._resolution(empty) is None
    empty.records.append({"grid_resolution_deg": "bad"})
    assert library._resolution(empty) is None


def test_malformed_preferences_and_windows_path(tmp_path, monkeypatch):
    monkeypatch.delenv("THERMODENSITY_PREFERENCES", raising=False)
    monkeypatch.setattr(preferences, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    path = preferences.default_preferences_path()
    assert path == tmp_path / "ThermoDensity Studio" / "preferences.json"
    path.parent.mkdir()
    path.write_text('{"disabled_models":false, "parameter_order": 0}')
    prefs = preferences.Preferences()
    assert prefs.disabled("models") == set() and prefs.parameter_order == ()
    with pytest.raises(ValueError, match="Unknown"):
        prefs.set_enabled("other", "one", True)


def test_json_ready_recurses_through_dataclasses_and_numpy():
    @dataclass
    class Sample:
        value: np.int32

    assert server.json_ready(Sample(np.int32(7))) == {"value": 7}
    assert server.json_ready(complex(1, 2)) == "(1+2j)"


@pytest.mark.parametrize("length", ["-1", "invalid"])
def test_invalid_body_length_closes_connection_before_read(length):
    handler = SimpleNamespace(
        headers={"Content-Length": length}, close_connection=False, rfile=Mock()
    )
    with pytest.raises(ApiError, match="Content-Length"):
        server.StudioHandler._read_json(handler)
    assert handler.close_connection
    handler.rfile.read.assert_not_called()


def test_stale_and_unaligned_results_cannot_be_compared(console_factory, monkeypatch):
    from thermodensity.web.state import MAX_COMPARISON_GROUPS

    state = console_factory().state
    assert state._comparison_views([]) == []
    assert state._default_pair([]) == (None, None)
    assert not state._aligned([])
    with pytest.raises(ApiError, match="先选择结果 A"):
        state.map_payload({"page": "comparison", "b": "id:second"})
    with pytest.raises(ApiError, match="不存在"):
        state.section_payload({"results": "missing"})
    with pytest.raises(ApiError, match="最多"):
        state.section_payload({"results": ",".join(["x"] * (MAX_COMPARISON_GROUPS + 1))})
    with pytest.raises(ApiError, match="first"):
        state._series_requests(grid_payload(series={"end": TIME, "step_hours": 0}))
    for shape in ((4,), (5, 7)):
        with pytest.raises(ApiError, match="全球网格"):
            state._grid_request(SimpleNamespace(request=SimpleNamespace(shape=shape)))
    left = SimpleNamespace(
        request=SimpleNamespace(shape=(1, 2)), latitude_deg=[0, 0], longitude_deg=[0, 1]
    )
    right = SimpleNamespace(request=left.request, latitude_deg=[0, 0], longitude_deg=[1, 0])
    with pytest.raises(ApiError, match="顺序"):
        state._require_same_grid(left, right)
    entry = SimpleNamespace(outcome=None, kind="series", result_id="old")
    monkeypatch.setattr(state.library, "get", Mock(side_effect=[entry, None]))
    with pytest.raises(ApiError, match="已失效") as stale:
        state.select_result({"result_id": "old"})
    assert stale.value.status == 409
    monkeypatch.setattr(state, "_parse_result_ref", Mock(return_value=(entry, left)))
    for b in ("", "id:second"):
        with pytest.raises(ApiError, match="只接受全球网格"):
            state.globe_payload({"page": "comparison", "a": "id:first", "b": b})


def test_history_subset_and_single_model_sampling(console_factory):
    console = console_factory()
    state = console.state

    def run(payload):
        job = state.start_simulation(payload)
        assert wait_job(console.client, job["id"])["status"] == "completed"
        return state.grid.fields[0].run_id

    first = run(grid_payload())
    second = run(grid_payload(models=[{"model": "second", "mode": "database"}]))
    with pytest.raises(ApiError, match="同一任务"):
        state.select_runs([first, second])
    with pytest.raises(ApiError, match="需要两个"):
        state.globe_payload({"view": "diff:absolute"})
    job = state.start_history_open([first])
    result = wait_job(console.client, job["id"])
    assert result["status"] == "completed" and len(state.grid.fields) == 1
    sample = state.sample(dict(page="comparison", latitude=0, longitude=0, sample_run_ids=[first]))
    assert "选择结果 B" in sample["message"]
    assert sample["rows"][0][2:4] == ["—", "—"]


def test_workspace_open_failure_keeps_old_workspace(console_factory, tmp_path, monkeypatch):
    from thermodensity.web.state import DesktopWorkspace

    state = console_factory().state
    previous = state.workspace
    monkeypatch.setattr(DesktopWorkspace, "open", Mock(side_effect=OSError("fixture")))
    with pytest.raises(ApiError, match="无法打开") as error:
        state.set_root({"data_root": str(tmp_path / "new")})
    assert error.value.status == 500 and state.workspace is previous
    path = tmp_path / "file"
    path.write_bytes(b"keep")
    with pytest.raises(ApiError, match="无法创建"):
        state._export_directory({"directory": str(path)}, "grid")
    assert path.read_bytes() == b"keep"
    with monkeypatch.context() as patch:
        patch.setattr(state, "_job", SimpleNamespace(active=True))
        with pytest.raises(ApiError, match="运行中") as busy:
            state.ensure_idle()
        assert busy.value.status == 409


def test_sync_reports_failed_products_separately_from_missing_spans(console_factory):
    from datetime import timedelta

    from thermodensity.data.types import TimeWindow, parse_utc
    from thermodensity.services.desktop_data import SyncOutcome

    state = console_factory().state
    data = state.workspace.data
    first, second = data.products[:2]
    start = parse_utc(TIME)
    window = TimeWindow(start, start + timedelta(hours=1))
    missing = SimpleNamespace(after=SimpleNamespace(complete=False, spans=[]), jobs=[])
    report = state._batch_sync_payload(
        "all",
        "check",
        window,
        [SyncOutcome(first, error="fixture"), SyncOutcome(second, result=missing)],
        data.jobs(),
    )
    assert not report["complete"] and report["summary"]["failed"] == 1
    assert [row[2] for row in report["targets"]["rows"]] == ["失败", "含缺口"]
