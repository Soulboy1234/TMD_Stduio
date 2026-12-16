"""HTTP-level coverage of the perturbation panel's driver curves and reference runs."""

import base64
import json
from collections.abc import Callable
from typing import Any

import pytest
from conftest import Console, grid_payload, perturbation_source, wait_job

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def image_bytes(payload: dict[str, Any]) -> bytes:
    return base64.b64decode(payload["image"].split(",", 1)[1])


def run_series(console: Console, output: str = "time_series", **extra: Any) -> dict[str, Any]:
    payload = grid_payload(output=output, **extra)
    if output == "time_series":
        payload["series"] = {
            "end": "2025-01-01T15:00:00Z",
            "step_hours": 1,
            "latitude": 10,
            "longitude": 20,
        }
    else:
        payload["section"] = {
            "end": "2025-01-01T15:00:00Z",
            "step_hours": 1,
            "fixed": 120,
            "resolution_deg": 5,
        }
    status, job = console.client.post("/api/simulation", payload)
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    return finished["result"]


def test_perturbation_inputs_list_models_and_curves(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    run_series(console)
    status, payload = console.client.get("/api/perturbation/inputs")
    assert status == 200, payload
    assert payload["kind"] == "series"
    assert payload["window"]["samples"] == 4
    assert payload["truncated"] is False
    assert [model["model_id"] for model in payload["models"]] == ["first", "second"]

    first, second = payload["models"]
    assert first["model_name"] == "first"
    assert first["driver_mode"] == "database"
    assert [curve["name"] for curve in first["curves"]] == ["flux"]
    assert [curve["unit"] for curve in first["curves"]] == ["sfu"]
    # 恒定驱动压缩成阶梯的两端，仍覆盖整个窗口。
    assert len(first["curves"][0]["times"]) == 2
    assert first["curves"][0]["values"] == [10.0, 10.0]
    assert second["curves"][0]["values"] == [20.0, 20.0]
    assert [item["name"] for item in first["reference"]] == ["flux"]
    assert first["reference"][0]["value"] == pytest.approx(10.0)
    assert first["reference"][0]["minimum"] == 1
    assert first["reference"][0]["maximum"] == 500
    assert payload["result"] is None


def test_perturbation_compute_subtracts_the_quiet_reference(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    run_series(console)
    status, job = console.client.post(
        "/api/perturbation",
        {
            **perturbation_source(console.client, "first"),
            "model": "first",
            "reference": {"flux": 1},
        },
    )
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    result = finished["result"]
    assert image_bytes(result).startswith(PNG_SIGNATURE)
    assert result["kind"] == "series"
    assert len(result["rows"]) == 1
    name, reference_id, minimum, maximum, mean, median, rms = result["rows"][0]
    assert name == "first" and reference_id
    # 合成内核：ρ = 1e-12 + lat·1e-15 + lon·1e-16 + flux·1e-16，只有 flux 变化。
    for value in (minimum, maximum, mean, median, rms):
        assert float(value) == pytest.approx(9e-16, rel=1e-9)
    assert "参考运行" in "\n".join(result["diagnostics"])
    assert "flux=1" in "\n".join(result["diagnostics"])

    status, inputs = console.client.get("/api/perturbation/inputs")
    assert inputs["result"]["rows"][0][0] == "first"

    status, history = console.client.get("/api/history?model=first")
    manual = [run for run in history["runs"] if run["driver_mode"] == "manual"]
    assert manual and manual[0]["run_id"] == reference_id


def test_perturbation_is_saved_under_the_data_root_and_restored(
    console_factory: Callable[..., Console],
) -> None:
    """计算完成后写入 perturbations/，内存清空后仍能从数据根恢复。"""
    console = console_factory()
    run_series(console)
    status, job = console.client.post(
        "/api/perturbation",
        {
            **perturbation_source(console.client, "first"),
            "model": "first",
            "reference": {"flux": 1},
        },
    )
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    reference_id = finished["result"]["rows"][0][1]

    directory = console.state.settings.data_root / "perturbations"
    manifests = list(directory.glob("*.json"))
    arrays = list(directory.glob("*.npy"))
    assert len(manifests) == 1 and len(arrays) == 1
    manifest = json.loads(manifests[0].read_text(encoding="utf-8"))
    assert manifest["version"] == 1
    assert manifest["model_id"] == "first"
    assert manifest["kind"] == "series"
    assert manifest["reference_run_id"] == reference_id
    assert manifest["source_run_id"] == console.state.series.fields[0].run_id
    assert manifest["stats"]["mean"] == pytest.approx(9e-16, rel=1e-9)
    assert "已保存" in "\n".join(finished["result"]["diagnostics"])

    # 结果仍保留在结果库，但内存缓存被清空后，面板应按源运行 ID 从磁盘恢复。
    console.state.perturbations.clear()
    status, inputs = console.client.get("/api/perturbation/inputs")
    assert status == 200, inputs
    assert inputs["result"] is not None
    assert inputs["result"]["rows"][0][0] == "first"
    assert "已保存" in "\n".join(inputs["result"]["diagnostics"])


def test_perturbation_keeps_one_row_per_model(console_factory: Callable[..., Console]) -> None:
    console = console_factory()
    run_series(console)
    for model, flux in (("first", 1), ("second", 2)):
        status, job = console.client.post(
            "/api/perturbation",
            {
                **perturbation_source(console.client, model),
                "model": model,
                "reference": {"flux": flux},
            },
        )
        assert status == 202, job
        finished = wait_job(console.client, job["id"])
        assert finished["status"] == "completed", finished
    result = finished["result"]
    assert [row[0] for row in result["rows"]] == ["first", "second"]
    assert float(result["rows"][0][4]) == pytest.approx(9e-16, rel=1e-9)
    assert float(result["rows"][1][4]) == pytest.approx(18e-16, rel=1e-9)

    # 重算一个模型只替换该模型那一行。
    status, job = console.client.post(
        "/api/perturbation",
        {
            **perturbation_source(console.client, "second"),
            "model": "second",
            "reference": {"flux": 20},
        },
    )
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    assert [row[0] for row in finished["result"]["rows"]] == ["first", "second"]
    assert float(finished["result"]["rows"][1][4]) == pytest.approx(0.0, abs=1e-30)


def test_perturbation_on_a_section_result(console_factory: Callable[..., Console]) -> None:
    console = console_factory()
    result = run_series(console, output="latitude_time")
    assert result["kind"] == "section"
    status, inputs = console.client.get("/api/perturbation/inputs")
    assert status == 200, inputs
    assert inputs["kind"] == "section"
    assert [model["model_id"] for model in inputs["models"]] == ["first", "second"]

    status, job = console.client.post(
        "/api/perturbation",
        {
            **perturbation_source(console.client, "first"),
            "model": "first",
            "reference": {"flux": 10},
        },
    )
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    assert image_bytes(finished["result"]).startswith(PNG_SIGNATURE)
    assert float(finished["result"]["rows"][0][5]) == pytest.approx(0.0, abs=1e-30)


def test_perturbation_rejects_bad_requests(console_factory: Callable[..., Console]) -> None:
    console = console_factory()
    status, body = console.client.get("/api/perturbation/inputs")
    assert status == 400 and "时间序列" in body["error"]

    run_series(console)
    status, body = console.client.post(
        "/api/perturbation",
        {
            **perturbation_source(console.client, "first"),
            "model": "missing",
            "reference": {"flux": 1},
        },
    )
    assert status == 400 and "不包含该模型" in body["error"]

    status, body = console.client.post(
        "/api/perturbation", {**perturbation_source(console.client, "first"), "model": "first"}
    )
    assert status == 400 and "参考值" in body["error"]

    status, body = console.client.post(
        "/api/perturbation",
        {
            **perturbation_source(console.client, "first"),
            "model": "first",
            "reference": {"flux": 900},
        },
    )
    assert status == 400 and "参考值需在" in body["error"]

    status, body = console.client.post(
        "/api/perturbation",
        {
            **perturbation_source(console.client, "first"),
            "model": "first",
            "reference": {"other": 1},
        },
    )
    assert status == 400 and "缺少参考值" in body["error"]


def test_perturbation_needs_a_time_result(console_factory: Callable[..., Console]) -> None:
    console = console_factory()
    status, job = console.client.post("/api/simulation", grid_payload())
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    status, body = console.client.get("/api/perturbation/inputs")
    assert status == 400 and "时间序列" in body["error"]


def test_perturbation_clears_when_the_result_changes(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    run_series(console)
    status, job = console.client.post(
        "/api/perturbation",
        {
            **perturbation_source(console.client, "first"),
            "model": "first",
            "reference": {"flux": 1},
        },
    )
    assert status == 202, job
    wait_job(console.client, job["id"])
    run_series(console)
    status, inputs = console.client.get("/api/perturbation/inputs")
    assert status == 200
    assert inputs["result"] is None
