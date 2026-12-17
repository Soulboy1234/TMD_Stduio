"""UI-07. Synthetic UTC input errors stay separate from raw diagnostics."""

import json
from pathlib import Path

import pytest
from conftest import TIME, grid_payload, upload_flux, wait_job


def test_half_open_windows_use_one_message_and_preserve_diagnostics(console_factory):
    console = console_factory()
    product = console.state.workspace.data.products[0]
    source = {"source": product.source, "product_id": product.product_id}
    for start, end, reason, diagnostic in (
        (TIME, TIME, "开始时间必须早于结束时间", "The start must precede the end"),
        (TIME, "2025-01-01T20:00:00+08:00", "开始时间必须早于结束时间", "precede"),
        (TIME, "2024-12-31T23:59:59Z", "开始时间必须早于结束时间", "precede"),
        ("bad", TIME, "开始时间", "Invalid UTC timestamp"),
        (TIME, "2025-02-29T01:30:00Z", "结束时间", "day is out of range"),
        (TIME, "2025-01-02T12:00:00", "时区", "timezone-aware"),
        (TIME, "2025-01-02T12:00:00.1234567Z", "微秒", "microsecond"),
    ):
        responses = []
        for route in ("/api/browse", "/api/sync", "/api/sync/batch"):
            code, reply = console.client.post(route, {**source, "start": start, "end": end})
            assert code == 400
            assert "UTC 区间无效" in reply["error"] and reason in reply["error"]
            assert diagnostic in reply["diagnostic"] and diagnostic not in reply["error"]
            responses.append(reply)
        assert responses[0] == responses[1] == responses[2]
    assert console.state.job_view(None) is None
    code, job = console.client.post(
        "/api/browse", {"start": TIME, "end": "2025-01-01T20:00:01+08:00"}
    )
    assert code == 202 and wait_job(console.client, job["id"])["status"] == "completed"


def test_bad_utc_across_density_preview_and_set(console_factory):
    console = console_factory()
    client = console.client
    invalid = "2025-01-01T12:00:61Z"
    for output in ("global_grid", "time_series", "latitude_time", "longitude_time"):
        group = "series" if output == "time_series" else "section"
        data = grid_payload(
            output=output,
            models=[dict(model="first", mode="manual")],
            manual_files=[upload_flux(client, [TIME])],
        )
        data[group] = {"end": TIME, "fixed": 0}
        for route in ("/api/simulation", "/api/manual/preview"):
            code, reply = client.post(route, {**data, "time": invalid})
            assert code == 400 and "UTC" in reply["error"] and "时区" in reply["error"]
            assert "second must be" in reply["diagnostic"]
            if output != "global_grid":
                code, reply = client.post(route, {**data, group: {"end": invalid}})
                assert code == 400 and "结束时间" in reply["error"]
                assert "second must be" in reply["diagnostic"]
    code, result = client.post("/api/sync/windows", {"time": "bad"})
    assert code == 400 and "时区" in result["error"]
    assert not (console.state.settings.data_root / "raw" / "manual").exists()
    assert console.state.job_view(None) is None


@pytest.mark.parametrize("output", ["time_series", "latitude_time", "longitude_time"])
def test_inclusive_density_end_is_a_valid_single_sample(console_factory, output):
    client = console_factory().client
    key = "series" if output == "time_series" else "section"
    request = grid_payload(output=output, models=[dict(model="first", mode="database")])
    request[key] = {"end": "2024-12-31T23:59:59Z", "fixed": 0}
    status, error = client.post("/api/simulation", request)
    assert status == 400 and "结束时间不能早于开始时间" in error["error"]
    request[key]["end"] = request["time"]
    status, error = client.post(
        "/api/simulation", {**request, key: {**request[key], "step_hours": 1e300}}
    )
    assert status == 400 and "时间步长超出" in error["error"] and error["diagnostic"]
    code, job = client.post("/api/simulation", request)
    assert code == 202
    done = wait_job(client, job["id"])
    assert done["status"] == "completed", done
    assert done["result"]["fields"][0]["shape"][0] == 1


def test_orbit_utc_feedback_for_http_and_background_failures(console_factory):
    client = console_factory().client
    request = json.loads(
        (Path(__file__).parents[1] / "fixtures/orbit/synthetic_request.json").read_text()
    )
    code, result = client.post(
        "/api/orbit/duration", {"epoch": "2025-01-01T00:00:00", "value": 1, "unit": "hours"}
    )
    assert code == 400 and "时区" in result["error"]
    assert result["diagnostic"] == "epoch: timezone is required"
    code, result = client.post(
        "/api/orbit/duration",
        {
            "epoch": TIME,
            "value": 1.5,
            "unit": "months",
        },
    )
    assert code == 400 and "正整数" in result["error"]
    assert "calendar months" in result["diagnostic"]
    request["forces"]["drag"] = True
    for end, copy_to_environment, reason, detail in (
        ("bad", False, "结束时间", "ISO 8601"),
        ("2025-01-03T00:00:00Z", False, "未覆盖", "extrapolation refused"),
        ("2025-12-31T00:00:00Z", False, "180 天", "maximum 180 days"),
        ("2025-01-01T00:01:00.0000001Z", False, "微秒", "microsecond"),
        (request["initial_state"]["epoch"], False, "开始时间必须早于结束时间", "must follow epoch"),
        ("2024-12-31T23:59:59Z", True, "环境", "valid_end must follow valid_start"),
    ):
        request["end"] = end
        if copy_to_environment:
            request["environment"]["valid_end"] = end
        code, job = client.post("/api/orbit/validate", request)
        assert code == 202
        done = wait_job(client, job["id"])
        assert done["status"] == "failed"
        assert reason in done["error"] and done["error"] in done["message"]
        assert detail in done["diagnostic"]
        assert "input_value" not in done["diagnostic"]
        assert "validation error" not in done["message"]
