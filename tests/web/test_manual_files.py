"""End-to-end CSV workflow with isolated workspaces and synthetic drivers."""

import base64
import json
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
from conftest import TIME, ExampleAdapter, grid_payload, upload_csv, wait_job

from thermodensity.core.config import AppSettings
from thermodensity.services.backup_service import create_backup, restore_backup

END = "2025-01-01T13:00:00Z"
HEADER = "time_utc,flux (sfu)"
INPUT = f"\ufeff{HEADER}\r\n{TIME},100\r\n{END},110\r\n".encode()
MODEL = {"model": "first", "mode": "manual"}


def upload(client, raw=INPUT, model="first"):
    return upload_csv(client, raw, model)


def finish(client, path, data, error=None):
    code, r = client.post("/api/" + path, data)
    assert code == 202, r
    job = wait_job(client, r["id"])
    if error:
        assert job["status"] == "failed" and error in job["error"], job.get("error")
    else:
        assert job["status"] == "completed", job.get("error")
    return job["result"]


def inputs(output, file):
    return grid_payload(
        output=output,
        models=[MODEL],
        manual_files=[file],
        series=dict(end=END, step_hours=1),
        section=dict(end=END, step_hours=1, fixed=20, resolution_deg=5),
    )


@pytest.mark.parametrize(
    "output", ["global_grid", "time_series", "latitude_time", "longitude_time"]
)
def test_density_only_accepts_csv(console_factory, output):
    console = console_factory()
    client = console.client
    payload = inputs(output, upload(client))
    payload["manual"] = {"filename": "unused.json", "content": "{}"}
    for mixed in (True, False):
        if not mixed:
            del payload["manual_files"]
        for endpoint in ("/api/manual/preview", "/api/simulation"):
            code, result = client.post(endpoint, payload)
            assert code == 400 and "CSV" in result["error"]
    assert console.state.job_view() is None
    assert not (console.state.settings.data_root / "raw/manual").exists()


@pytest.mark.parametrize(
    "output", ["global_grid", "time_series", "latitude_time", "longitude_time"]
)
def test_template_preview_run_restore_and_hash(console_factory, tmp_path, output):
    console = console_factory()
    client = console.client
    doc = upload(client)
    payload = inputs(output, doc | dict(scenario="historical", source="用户声明的合成测试来源"))
    grid = output == "global_grid"
    result = finish(client, "manual/template", payload)
    body = (
        ZipFile(BytesIO(base64.b64decode(result["content_base64"])))
        .read("drivers-first.csv")
        .decode()
        .splitlines()
    )
    assert body[0] == HEADER and len(body) == (2 if grid else 3)
    result = finish(client, "manual/preview", payload)["first"]
    assert result["unused"] == int(grid) and result["tags"][TIME]["flux"] == [TIME]
    assert result["sample"] == [[TIME, 100], [END, 110]]
    assert not (console.state.settings.data_root / "raw/manual").exists()
    finish(client, "simulation", payload)
    state = console.state
    outcome = state.grid if grid else state.series if output == "time_series" else state.section
    run_id = outcome.fields[0].run_id
    details = state.workspace.history.details(run_id)
    source = details["request"]["manual_source"]
    assert source["format"] == "csv-v1" and source["sampling"] == "linear"
    assert source["source"] == "用户声明的合成测试来源" and source["scenario"] == "historical"
    assert source["sha256"] == doc["sha256"] and source["filename"] == "test.csv"
    path = state.settings.data_root / source["path"]
    assert path.read_bytes() == INPUT
    saved = outcome.fields[0].density_kg_m3.copy()
    finish(client, "history/open", {"run_ids": [run_id]})
    if not grid:
        return
    exported = finish(client, "export", {"directory": str(tmp_path / "csv-exports")})
    summary = (Path(exported["path"]) / "summary.json").read_text()
    assert doc["sha256"] in summary and "csv-v1" in summary and "test.csv" in summary
    finish(client, "history/rerun", {"run_ids": [run_id]})
    np.testing.assert_array_equal(state.grid.fields[0].density_kg_m3, saved)
    assert state.grid.records[0]["status"] == "cache_hit"
    finish(client, "simulation", inputs(output, doc))
    assert state.grid.records[0]["status"] != "cache_hit"
    assert state.grid.records[0]["request"]["manual_source"]["scenario"] is None
    backup = tmp_path / "backup"
    restored = tmp_path / "restore"
    create_backup(state.settings.data_root, backup)
    restore_backup(backup, restored)
    other = console_factory(AppSettings(data_root=restored))
    finish(other.client, "history/rerun", {"run_ids": [run_id]})
    assert (restored / source["path"]).read_bytes() == INPUT
    path.write_bytes(INPUT.replace(b"100", b"120"))
    finish(client, "history/rerun", {"run_ids": [run_id]}, "校验失败")
    finish(client, "simulation", payload, "归档")


def test_bulk_and_bad_binding_no_partial_run(console_factory):
    console = console_factory(
        adapters=[ExampleAdapter(name, 0) for name in ("first", "second", "third")]
    )
    client = console.client
    doc = upload(client)
    doc["source"] = "仅补充用途说明的合成样本"
    second = upload(client, INPUT.replace(b"100", b"80"), "second")
    second.update(scenario="hypothetical", source="情景对照")
    models = [MODEL, dict(model="second", mode="manual")]
    payload = grid_payload(models=models, manual_files=[second, doc])
    archive = finish(client, "manual/template", payload)
    with ZipFile(BytesIO(base64.b64decode(archive["content_base64"]))) as files:
        assert files.namelist() == [
            "drivers-first.csv",
            "drivers-first.README.txt",
            "drivers-second.csv",
            "drivers-second.README.txt",
        ]
    for rows in (
        [],
        [doc],
        [doc, doc],
        [doc, dict(doc, model="second")],
        [second, dict(doc, model="third")],
    ):
        assert client.post("/api/simulation", dict(payload, manual_files=rows))[0] == 400
    assert client.post("/api/simulation", dict(payload, manual={"content": "{}"}))[0] == 400
    assert client.post("/api/manual/template", grid_payload())[0] == 400
    models.append(dict(model="third", mode="database"))
    bad = dict(second, sha256="0" * 64)
    finish(client, "simulation", dict(payload, manual_files=[bad, doc]), "校验失败")
    service = console.state.workspace.simulation.models
    assert service.registry.get("first").calls == 0 and not service.resolver.modes
    finish(client, "simulation", payload)
    records = console.state.grid.records
    assert [r["request"].get("manual_source", {}).get("sha256") for r in records] == [
        doc["sha256"],
        second["sha256"],
        None,
    ]
    first_input, second_input = [r["request"]["manual_source"] for r in records[:2]]
    assert first_input["scenario"] is None and first_input["source"] == doc["source"]
    assert second_input["scenario"] == "hypothetical" and second_input["source"] == "情景对照"
    assert client.post("/api/manual/import", dict(upload=doc["upload"], release=True))[0] == 200
    assert client.post("/api/simulation", payload)[0] == 400
    old = console.state.manual_files
    assert (
        client.post(
            "/api/workspace",
            {"data_root": str(console.state.settings.data_root.parent / "switched")},
        )[0]
        == 200
    )
    assert not console.state.manual_files.uploads and old is not console.state.manual_files
    with pytest.raises(ValueError, match="失效"):
        console.state.manual_files.bind(payload, {"first", "second"})


def test_coverage_and_forecast_guards(console_factory):
    console = console_factory()
    c = console.client
    doc = upload(c)
    body = inputs("time_series", doc)
    stats = finish(c, "manual/preview", dict(body, series=dict(end=END, step_hours=0.5)))["first"]
    assert stats["interpolated"] == 1 and stats["unused"] == 0
    forecast = dict(doc, scenario="forecast", source="synthetic test only", issued_at=TIME)
    confirmed = dict(forecast, use_coverage=True)
    for row, message in [
        (dict(doc, interpolation="step"), "线性"),
        (dict(doc, issued_at=TIME), "仅外部预报"),
        (dict(doc, scenario="historical", source="合成假设，可编辑"), "合成"),
        (dict(doc, scenario="forecast"), "来源"),
        (forecast, "请确认"),
        (dict(forecast, issued_at="2025-01-01"), "签发 UTC"),
        (dict(confirmed, valid_start=TIME), "一种"),
        (dict(confirmed, issued_at=END), "不能晚于"),
        (dict(forecast, valid_start=TIME, valid_end=TIME), "预报有效期"),
        (confirmed, "接受预报驱动"),
    ]:
        finish(c, "manual/preview", dict(body, manual_files=[row]), message)
    body["quality"]["allow_predicted"] = True
    finish(c, "simulation", dict(body, manual_files=[confirmed]))
    record = console.state.workspace.history.details(console.state.series.fields[0].run_id)
    assert record["inputs"][0]["source_records"][0]["prediction_status"] == "predicted"
    assert record["request"]["manual_source"]["issued_at"] == TIME
    one = upload(c, INPUT.split(END.encode())[0])
    single = inputs("global_grid", dict(confirmed, **one))
    single["quality"]["allow_predicted"] = True
    finish(c, "manual/preview", single)
    finish(c, "simulation", single)


def test_orbit_uses_only_active_csv_and_freezes_forecast(console_factory):
    adapter = ExampleAdapter("first", 0)
    adapter.metadata = replace(adapter.metadata, orbit_supported=True, orbit_driver_cadence_s=3600)
    console = console_factory(adapters=[adapter])
    client = console.client
    data = json.loads(
        (Path(__file__).parents[1] / "fixtures/orbit/synthetic_request.json").read_text()
    )
    start = data["initial_state"]["epoch"]
    end = data["end"] = "2025-01-01T00:00:30Z"
    raw = f"{HEADER}\n{start},100\n{end},110\n".encode()
    doc = upload(client, raw)
    forecast = dict(
        doc,
        source="synthetic forecast test",
        issued_at=start,
        valid_start=start,
        valid_end=end,
        scenario="forecast",
    )
    payload = dict(time=start, end=end, models=[MODEL], orbit=True, manual_files=[forecast])
    tpl = finish(client, "manual/template", payload)
    assert (
        ZipFile(BytesIO(base64.b64decode(tpl["content_base64"])))
        .read("drivers-first.csv")
        .decode()
        .splitlines()[0]
        == HEADER
    )
    assert client.post("/api/manual/template", dict(payload, models=[MODEL, MODEL]))[0] == 400
    for flag, msg in [("allow_predicted", "接受预报"), ("allow_unknown", "未发布质量")]:
        finish(
            client,
            "manual/preview",
            dict(payload, quality={"allow_predicted": True, flag: False}),
            msg,
        )
    preview = finish(client, "manual/preview", payload)
    assert preview["sha256"] == doc["sha256"] and preview["sampling"] == "linear"
    assert client.post("/api/manual/template", dict(payload, end=start))[0] == 400
    finish(
        client,
        "manual/preview",
        dict(payload, manual_files=[dict(doc, interpolation="tmd_minute_linear")]),
        "线性",
    )
    finish(client, "manual/preview", dict(payload, manual_files=[doc], end=END), "覆盖")
    data["environment"].update(
        kind="model", model="first", density_kg_m3=None, driver_mode="manual"
    )
    data["manual_files"] = [forecast]
    assert client.post("/api/orbit/run", dict(data, manual_files=[doc, doc]))[0] == 400
    frozen = finish(client, "orbit/manual-config", data)
    assert "manual_files" not in frozen
    assert client.post("/api/orbit/run", dict(frozen, manual_files=[doc]))[0] == 400
    finish(client, "orbit/validate", data)
    run = finish(client, "orbit/run", data)
    code, request = client.get("/api/orbit/request?run_id=" + run["run_id"])
    assert code == 200 and "manual_files" not in request
    env = request["environment"]
    assert env["manual_csv"] == dict(
        format="csv-v1", filename="test.csv", sha256=doc["sha256"], declared=True
    )
    assert env["source"] == forecast["source"] and env["scenario"] == "forecast"
    assert dict(env["drivers"])["flux"][0]["file_sha256"] == sha256(raw).hexdigest()
    assert frozen["environment"]["drivers"] == env["drivers"]
    frozen["environment"]["manual_csv"]["sha256"] = "0" * 64
    assert client.post("/api/orbit/normalize", frozen)[0] == 400
    assert client.post("/api/manual/import", dict(upload=doc["upload"], release=True))[0] == 200
    finish(client, "orbit/rerun", {"run_id": run["run_id"]})


def test_sparse_grid_history_keeps_linear_and_legacy_exact_distinct(console_factory):
    from thermodensity.core.grid import GridRequest
    from thermodensity.services.manual_preview import reload_csv

    console = console_factory()
    client = console.client
    doc = upload(client)
    req = inputs("global_grid", doc)
    req["time"] = "2025-01-01T12:30:00Z"
    req["quality"]["allow_interpolated"] = False
    finish(client, "simulation", req)
    grid = console.state.grid
    source = grid.records[0]["request"]["manual_source"]
    run_id = grid.fields[0].run_id
    finish(client, "history/rerun", {"run_ids": [run_id]})
    assert console.state.grid.records[0]["status"] == "cache_hit"
    models = console.state.workspace.simulation.models
    root = console.state.settings.data_root
    request = GridRequest("first", req["time"], 400, driver_mode="manual")
    assert reload_csv(models, request, root, source)["flux"].values == 105
    legacy = dict(source)
    legacy.pop("sampling")
    with pytest.raises(ValueError, match="精确节点"):
        reload_csv(models, request, root, legacy)
    with pytest.raises(ValueError, match="未知"):
        reload_csv(models, request, root, dict(source, sampling="invalid"))
    exact = GridRequest("first", TIME, 400, driver_mode="manual")
    assert reload_csv(models, exact, root, legacy)["flux"].values == 100
