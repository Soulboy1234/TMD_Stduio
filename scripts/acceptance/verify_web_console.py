"""Verify the browser console end to end over the loopback HTTP service.

The default checks use a synthetic offline workspace. Pass --data-root only
with an isolated copy. The extra requests use GET, but opening the workspace
can initialize or migrate the database and recover interrupted work.
"""

import argparse
import base64
import json
import platform
import sys
import tempfile
import time
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, field, replace
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from threading import Thread
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from thermodensity.core.config import AppSettings
from thermodensity.core.schemas import DensityField, DriverMode, SimulationRequest
from thermodensity.models.base import DriverRequirement, ModelMetadata, ValidationReport
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.registry import ModelRegistry
from thermodensity.services.desktop_workspace import DesktopWorkspace
from thermodensity.web.preferences import Preferences
from thermodensity.web.server import create_server
from thermodensity.web.state import StudioState

TIME = "2025-01-01T12:00:00Z"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
POLL_SECONDS = 60


# --------------------------------------------------------------------------- fixtures
# Mirrors tests/web/conftest.py so the script stays independent of pytest.


class SyntheticModel:
    """Deterministic kernel with a latitude/longitude gradient and a flux term."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.metadata = ModelMetadata(
            name,
            name,
            "1",
            None,
            "synthetic fixture",
            "synthetic fixture",
            (90, 700),
            (DriverRequirement("flux", "sfu", "fixture", lambda stamp: (stamp,), 1, 500),),
            frozenset(DriverMode),
        )

    def get_metadata(self) -> ModelMetadata:
        return self.metadata

    def validate_inputs(self, request: SimulationRequest, drivers: Any) -> ValidationReport:
        return ValidationReport()

    def calculate(self, request: SimulationRequest, drivers: Any) -> DensityField:
        return DensityField(
            request,
            "1",
            1.0e-12
            + request.latitude_deg * 1.0e-15
            + request.longitude_deg * 1.0e-16
            + drivers.values["flux"] * 1.0e-16,
        )


class SyntheticProvider:
    """Resolves the flux driver for both database and automatic modes."""

    def __init__(self, flux: float) -> None:
        self.flux = flux

    def resolve(self, request: SimulationRequest, metadata: ModelMetadata) -> Any:
        manual = SimulationRequest(
            model=request.model,
            time=request.time_utc,
            altitude_km=request.altitude_km,
            latitude=request.latitude_deg,
            longitude=request.longitude_deg,
            driver_mode=DriverMode.MANUAL,
        )
        resolved = DriverResolver({}).resolve(
            metadata, manual, {"flux": ManualValue(self.flux, "sfu", request.time_utc)}
        )
        return replace(resolved, mode=request.driver_mode, provider_id=str(request.driver_mode))


@dataclass
class Console:
    client: "Client"
    state: StudioState
    server: Any
    thread: Thread

    def stop(self) -> None:
        if not self.thread.is_alive():
            return
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=10)
        self.state.close()


class Client:
    def __init__(self, base: str) -> None:
        self.base = base

    def get(self, path: str, headers: dict[str, str] | None = None) -> tuple[int, Any]:
        return self._request("GET", path, None, headers)

    def raw(self, path: str) -> tuple[int, str, str]:
        with urlopen(self.base + path, timeout=30) as response:
            return response.status, response.headers.get_content_type(), response.read().decode()

    def post(self, path: str, payload: Any = None) -> tuple[int, Any]:
        return self._request("POST", path, payload)

    def _request(
        self,
        method: str,
        path: str,
        payload: Any,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, Any]:
        body = None if payload is None else json.dumps(payload).encode()
        request = Request(
            self.base + path,
            data=body,
            method=method,
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        try:
            with urlopen(request, timeout=30) as response:
                return response.status, json.loads(response.read() or b"null")
        except HTTPError as error:
            raw = error.read()
            try:
                return error.code, json.loads(raw)
            except json.JSONDecodeError:
                return error.code, raw.decode("utf-8", "replace")


def open_console(root: Path, preferences: Path, *, synthetic: bool = True) -> Console:
    settings = AppSettings(data_root=root)
    workspace = DesktopWorkspace.open(settings)
    if synthetic:
        workspace.simulation.models.registry = ModelRegistry(
            [SyntheticModel("synthetic-a"), SyntheticModel("synthetic-b")]
        )
        workspace.simulation.models.resolver = DriverResolver(
            {
                ("synthetic-a", DriverMode.DATABASE): SyntheticProvider(10),
                ("synthetic-b", DriverMode.AUTOMATIC): SyntheticProvider(20),
            }
        )
    state = StudioState(settings, Preferences(preferences), workspace)
    server = create_server(state, "127.0.0.1", 0)
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    return Console(Client(f"http://127.0.0.1:{server.server_port}"), state, server, thread)


def wait_job(client: Client, job_id: str, timeout: float = POLL_SECONDS) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, body = client.get(f"/api/job?id={job_id}")
        assert status == 200, body
        job = body["job"]
        assert job is not None, "job disappeared"
        if job["status"] != "running":
            return dict(job)
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not finish within {timeout:.0f}s")


def grid_payload(**extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "output": "global_grid",
        "time": TIME,
        "altitude_km": 400,
        "resolution_deg": 5,
        "models": [
            {"model": "synthetic-a", "mode": "database", "options": {}},
            {"model": "synthetic-b", "mode": "automatic", "options": {}},
        ],
        "synchronize": False,
        "quality": {
            "allow_provisional": True,
            "allow_unknown": True,
            "allow_interpolated": False,
            "allow_predicted": False,
        },
        "manual": None,
    }
    payload.update(extra)
    return payload


def image_bytes(payload: dict[str, Any]) -> bytes:
    return base64.b64decode(payload["image"].split(",", 1)[1])


# --------------------------------------------------------------------------- checks


def check_document(client: Client) -> dict[str, Any]:
    status, content_type, body = client.raw("/")
    assert status == 200, status
    assert content_type == "text/html", content_type
    assert "ThermoDensity Studio" in body
    assert "/static/app.js" in body and "/static/app.css" in body
    assert "PySide" not in body and "QApplication" not in body

    status, content_type, script = client.raw("/static/app.js")
    assert status == 200 and "javascript" in content_type, content_type
    assert "fetch(" in script
    status, content_type, style = client.raw("/static/app.css")
    assert status == 200 and "text/css" in content_type, content_type
    return {"html_bytes": len(body), "js_bytes": len(script), "css_bytes": len(style)}


def check_host_guard(client: Client) -> dict[str, Any]:
    status, _ = client.get("/api/bootstrap", headers={"Host": "console.example"})
    assert status == 403, f"foreign Host returned {status}"
    status, _ = client.get("/static/%2e%2e/state.py")
    assert status == 404, f"traversal returned {status}"
    status, body = client.get("/api/missing")
    assert status == 404 and isinstance(body, dict) and "error" in body
    return {"foreign_host": 403, "traversal": 404, "unknown_route": 404}


def check_bootstrap(client: Client, root: Path) -> dict[str, Any]:
    status, bootstrap = client.get("/api/bootstrap")
    assert status == 200, bootstrap
    assert bootstrap["app_name"] == "ThermoDensity Studio"
    assert Path(bootstrap["data_root"]) == root.resolve(), bootstrap["data_root"]
    assert [model["id"] for model in bootstrap["models"]] == ["synthetic-a", "synthetic-b"]
    assert bootstrap["modes"] and bootstrap["fields"]
    assert bootstrap["defaults"]["resolution_deg"] == 2
    assert bootstrap["auto_sync"] is True
    assert bootstrap["preferences"]["database_auto_sync"] is True
    return {
        "version": bootstrap["version"],
        "models": len(bootstrap["models"]),
        "fields": len(bootstrap["fields"]),
        "modes": len(bootstrap["modes"]),
    }


def check_grid_workflow(client: Client, root: Path) -> dict[str, Any]:
    status, job = client.post("/api/simulation", grid_payload())
    assert status == 202, job
    finished = wait_job(client, job["id"])
    assert finished["status"] == "completed", finished
    result = finished["result"]
    assert result["kind"] == "grid"
    assert [item["shape"] for item in result["fields"]] == [[37, 72], [37, 72]]
    assert [record["driver_mode"] for record in result["records"]] == ["database", "automatic"]

    status, view = client.get("/api/map?page=grid&view=both")
    assert status == 200, view
    assert [axis["title"] for axis in view["axes"]] == ["synthetic-a", "synthetic-b"]
    assert image_bytes(view).startswith(PNG_SIGNATURE), "map payload is not a PNG"

    status, sample = client.post("/api/sample", {"latitude": -15, "longitude": 60})
    assert status == 200, sample
    assert (sample["row"], sample["column"]) == (15, 48)
    assert len(sample["rows"]) == 2

    status, comparison = client.get("/api/results?page=comparison")
    assert status == 200, comparison
    assert [item["key"] for item in comparison["views"]][0] == "both"
    differences = [item["key"] for item in comparison["views"] if item["key"].startswith("diff:")]
    assert differences == ["diff:absolute", "diff:relative", "diff:log10"], differences
    for key in ("absolute", "relative", "log10"):
        status, view = client.get(f"/api/map?page=comparison&view=diff:{key}")
        assert status == 200, view
        assert view["axes"] and image_bytes(view).startswith(PNG_SIGNATURE)

    analysis = comparison["analysis"]
    assert analysis["aligned"] is True, analysis
    assert analysis["reference"]["role"] == "B", analysis["reference"]
    assert [row["role"] for row in analysis["rows"]] == ["A", "B"], analysis["rows"]
    assert analysis["rows"][0]["absolute_points"] == 37 * 72, analysis["rows"][0]
    assert analysis["rows"][0]["relative_percent"]["mean_absolute"] > 0, analysis["rows"][0]
    status, sample = client.post(
        "/api/sample", {"latitude": -15, "longitude": 60, "page": "comparison"}
    )
    assert status == 200, sample
    assert all(len(row) == 5 for row in sample["rows"]), sample["rows"]
    assert "偏差参照 · synthetic-b" in sample["message"], sample["message"]

    status, body = client.get("/api/map?page=grid&view=0&min=1&max=0")
    assert status == 400 and "色标" in str(body.get("error", "")), body

    run_ids = [item["run_id"] for item in result["fields"]]
    task_id = str(result["records"][0]["task_id"])
    return {
        "cells_per_model": result["fields"][0]["shape"],
        "sample": [sample["row"], sample["column"]],
        "difference_views": differences,
        "deviation_rows": len(analysis["rows"]),
        "run_ids": run_ids,
        "task_id": task_id,
    }


def check_series_workflow(client: Client) -> dict[str, Any]:
    payload = grid_payload(
        models=[{"model": "synthetic-a", "mode": "database", "options": {}}],
        output="time_series",
        series={
            "end": "2025-01-01T15:00:00Z",
            "step_hours": 1,
            "latitude": 31.2304,
            "longitude": 121.4737,
        },
    )
    status, job = client.post("/api/simulation", payload)
    assert status == 202, job
    finished = wait_job(client, job["id"])
    assert finished["status"] == "completed", finished
    assert finished["result"]["kind"] == "series"
    assert finished["result"]["fields"][0]["shape"] == [4]

    status, view = client.get("/api/series?scale=log")
    assert status == 200, view
    assert image_bytes(view).startswith(PNG_SIGNATURE)
    assert "4 个 UTC 采样点" in "\n".join(view["diagnostics"])

    # 同几何再跑一组换成另一模型：两组 UTC 轴与位置一致，三种差值视图都应可出图。
    status, job = client.post(
        "/api/simulation",
        {**payload, "models": [{"model": "synthetic-b", "mode": "automatic", "options": {}}]},
    )
    assert status == 202, job
    assert wait_job(client, job["id"])["status"] == "completed"
    status, groups = client.get("/api/library?kind=series")
    assert status == 200 and len(groups["results"]) >= 2, groups
    newest, previous = groups["results"][0], groups["results"][1]
    pair = f"{newest['id']},{previous['id']}"
    ref_a = f"{previous['id']}:{previous['models'][0]['model_id']}"
    ref_b = f"{newest['id']}:{newest['models'][0]['model_id']}"

    status, overlay = client.get(f"/api/series?scale=log&results={pair}&view=overlay")
    assert status == 200, overlay
    keys = [item["key"] for item in overlay["views"]]
    assert keys[0] == "overlay" and keys[1:] == ["diff:absolute", "diff:relative", "diff:log10"]
    # 未指定 A/B 时后端也给出可用的默认一对，并标明比较量。
    assert overlay["selection"]["a"] and overlay["selection"]["b"], overlay["selection"]
    assert overlay["selection"]["a"] != overlay["selection"]["b"], overlay["selection"]
    assert overlay["selection"]["quantity"] == "density", overlay["selection"]
    quantities = {item["key"]: item["available"] for item in overlay["quantities"]}
    assert quantities == {"density": True, "perturbation": False}, quantities
    for key in keys[1:]:
        status, difference = client.get(f"/api/series?scale=log&results={pair}&view={key}")
        assert status == 200, difference
        assert difference["view"] == key and difference["mode"] == "difference"
        assert difference["curves"] == 1, difference
        assert image_bytes(difference).startswith(PNG_SIGNATURE)

    # 显式 A/B：跨结果组指定两个模型，差值方向与参照都由选择决定。
    status, forward = client.get(
        f"/api/series?scale=log&results={pair}&a={ref_a}&b={ref_b}&view=diff:absolute"
    )
    assert status == 200, forward
    assert forward["selection"]["a"] == ref_a, forward["selection"]
    assert forward["selection"]["b"] == ref_b, forward["selection"]
    rows = forward["analysis"]["rows"]
    assert [row["role"] for row in rows] == ["A", "B"], rows
    assert [row["result_id"] for row in rows] == [previous["id"], newest["id"]], rows
    assert forward["analysis"]["reference"]["result_id"] == newest["id"], forward["analysis"]
    assert forward["diagnostics"][0].startswith("synthetic-a − synthetic-b"), forward["diagnostics"]

    status, swapped = client.get(
        f"/api/series?scale=log&results={pair}&a={ref_b}&b={ref_a}&view=diff:absolute"
    )
    assert status == 200, swapped
    assert [row["result_id"] for row in swapped["analysis"]["rows"]] == [
        newest["id"],
        previous["id"],
    ], swapped["analysis"]
    assert swapped["diagnostics"][0].startswith("synthetic-b − synthetic-a"), swapped["diagnostics"]
    mean_forward = float(forward["analysis"]["rows"][0]["absolute"]["mean"])
    mean_swapped = float(swapped["analysis"]["rows"][0]["absolute"]["mean"])
    assert mean_forward != 0 and abs(mean_forward + mean_swapped) <= abs(mean_forward) * 1e-12, (
        mean_forward,
        mean_swapped,
    )

    # 不完整的 A/B 与未知比较量都必须明确报错，而不是静默回退。
    status, error = client.get(f"/api/series?scale=log&results={pair}&b={ref_b}")
    assert status == 400 and "请先选择 A 模型" in str(error.get("error", "")), error
    status, error = client.get(f"/api/series?scale=log&results={pair}&quantity=energy")
    assert status == 400 and "未知比较量" in str(error.get("error", "")), error
    status, error = client.get(f"/api/series?scale=log&results={pair}&quantity=perturbation")
    assert status == 400 and "没有已保存的扰动值" in str(error.get("error", "")), error
    return {
        "samples": 4,
        "scale": "log",
        "difference_views": keys[1:],
        "selection": {"a": ref_a, "b": ref_b},
        "result_groups": [newest["id"], previous["id"]],
    }


def reference_request(
    panel: dict[str, Any], model: str, reference: dict[str, Any]
) -> dict[str, Any]:
    source = next(item for item in panel["models"] if item["model_id"] == model)
    return {
        "workspace_id": panel["workspace_id"],
        "result_id": panel["result_id"],
        "run_id": source["run_id"],
        "model": model,
        "reference": reference,
    }


def check_section_workflow(client: Client) -> dict[str, Any]:
    """剖面比较同样按 A/B 指定模型，相对差与偏差统计与时序同口径。"""

    def payload(model: str, mode: str, *, fixed: float = 121.4737) -> dict[str, Any]:
        return grid_payload(
            models=[{"model": model, "mode": mode, "options": {}}],
            output="latitude_time",
            section={
                "end": "2025-01-01T15:00:00Z",
                "step_hours": 1,
                "fixed": fixed,
                "resolution_deg": 5,
            },
        )

    status, job = client.post("/api/simulation", payload("synthetic-a", "database"))
    assert status == 202, job
    assert wait_job(client, job["id"])["status"] == "completed"
    status, job = client.post("/api/simulation", payload("synthetic-b", "automatic"))
    assert status == 202, job
    assert wait_job(client, job["id"])["status"] == "completed"

    status, groups = client.get("/api/library?kind=section")
    assert status == 200 and len(groups["results"]) >= 2, groups
    newest, previous = groups["results"][0], groups["results"][1]
    pair = f"{previous['id']},{newest['id']}"
    ref_a = f"{previous['id']}:{previous['models'][0]['model_id']}"
    ref_b = f"{newest['id']}:{newest['models'][0]['model_id']}"

    status, panels = client.get(f"/api/section?scale=log10&results={pair}")
    assert status == 200, panels
    keys = [item["key"] for item in panels["views"]]
    # 两组各含一个不同模型：旧的逐模型配对无法成立，A/B 让三种差值仍可用。
    assert keys == ["panels", "diff:absolute", "diff:relative", "diff:log10"], keys
    assert panels["selection"]["a"] == ref_a, panels["selection"]
    assert panels["selection"]["b"] == ref_b, panels["selection"]
    rows = panels["analysis"]["rows"]
    assert [row["role"] for row in rows] == ["A", "B"], rows
    assert rows[0]["total_points"] == 4 * 37, rows[0]
    assert panels["analysis"]["reference"]["result_id"] == newest["id"], panels["analysis"]

    status, relative = client.get(
        f"/api/section?scale=log10&results={pair}&a={ref_a}&b={ref_b}&view=diff:relative"
    )
    assert status == 200, relative
    assert relative["formula"] == "100 × (A − B) / B" and relative["unit"] == "%", relative
    assert image_bytes(relative).startswith(PNG_SIGNATURE)
    lines = "\n".join(relative["diagnostics"])
    assert "100 × (synthetic-a − synthetic-b) / synthetic-b" in lines, relative["diagnostics"]

    status, swapped = client.get(
        f"/api/section?scale=log10&results={pair}&a={ref_b}&b={ref_a}&view=diff:relative"
    )
    assert status == 200, swapped
    assert swapped["selection"]["a"] == ref_b, swapped["selection"]
    assert swapped["analysis"]["reference"]["result_id"] == previous["id"], swapped["analysis"]
    forward_mean = float(panels["analysis"]["rows"][0]["absolute"]["mean"])
    swapped_mean = float(swapped["analysis"]["rows"][0]["absolute"]["mean"])
    assert forward_mean != 0 and abs(forward_mean + swapped_mean) <= abs(forward_mean) * 1e-12, (
        forward_mean,
        swapped_mean,
    )

    status, error = client.get(f"/api/section?results={pair}&b={ref_b}")
    assert status == 400 and "请先选择 A 模型" in str(error.get("error", "")), error

    # 扰动值作为剖面比较量：先给当前结果算一份 Δρ，再按 A/B 并列各模型的分面。
    status, inputs = client.get("/api/perturbation/inputs")
    assert status == 200 and inputs["kind"] == "section", inputs
    model = inputs["models"][0]
    defaults = {item["name"]: item["value"] for item in model["reference"]}
    assert defaults, inputs
    status, job = client.post(
        "/api/perturbation", reference_request(inputs, model["model_id"], defaults)
    )
    assert status == 202, job
    assert wait_job(client, job["id"])["status"] == "completed"
    status, drift = client.get(f"/api/section?scale=log10&results={pair}&quantity=perturbation")
    assert status == 200, drift
    assert drift["mode"] == "perturbation" and drift["panels"] == 1, drift
    assert drift["selection"]["quantity"] == "perturbation", drift
    assert drift["analysis"] is None, drift
    quantities = {item["key"]: item["available"] for item in drift["quantities"]}
    assert quantities == {"density": True, "perturbation": True}, quantities
    assert any("没有可用的扰动值" in line for line in drift["diagnostics"]), drift["diagnostics"]
    status, error = client.get(
        f"/api/section?scale=log10&results={pair}&quantity=perturbation&view=diff:relative"
    )
    assert status == 400 and "A、B 都有已保存的 Δρ" in str(error.get("error", "")), error

    # 同一组剖面里两个模型都算过 Δρ 后，扰动值也给出三种差值视图与统计表。
    status, job = client.post(
        "/api/simulation",
        grid_payload(
            models=[
                {"model": "synthetic-a", "mode": "database", "options": {}},
                {"model": "synthetic-b", "mode": "automatic", "options": {}},
            ],
            output="latitude_time",
            section={
                "end": "2025-01-01T15:00:00Z",
                "step_hours": 1,
                "fixed": 121.4737,
                "resolution_deg": 5,
            },
        ),
    )
    assert status == 202, job
    assert wait_job(client, job["id"])["status"] == "completed"
    status, groups = client.get("/api/library?kind=section")
    assert status == 200 and groups["results"], groups
    mixed_group = groups["results"][0]
    status, inputs = client.get("/api/perturbation/inputs")
    assert status == 200 and inputs["kind"] == "section", inputs
    defaults = {
        item["model_id"]: {entry["name"]: entry["value"] for entry in item["reference"]}
        for item in inputs["models"]
    }
    assert len(defaults) == 2, inputs
    for model_id, reference in defaults.items():
        status, job = client.post(
            "/api/perturbation", reference_request(inputs, model_id, reference)
        )
        assert status == 202, job
        assert wait_job(client, job["id"])["status"] == "completed"
    mixed_url = f"/api/section?scale=log10&results={mixed_group['id']}&quantity=perturbation"
    status, mixed = client.get(mixed_url)
    assert status == 200, mixed
    mixed_views = [item["key"] for item in mixed["views"]]
    assert mixed_views == ["panels", "diff:absolute", "diff:relative", "diff:log10"], mixed_views
    assert mixed["analysis"]["quantity"] == "perturbation", mixed["analysis"]
    assert mixed["analysis"]["aligned"] is True, mixed["analysis"]
    status, relative = client.get(f"{mixed_url}&view=diff:relative")
    assert status == 200, relative
    assert "|Δρ_B|" in relative["formula"], relative
    assert image_bytes(relative).startswith(PNG_SIGNATURE)
    return {
        "samples": 4,
        "coordinates": 37,
        "difference_views": keys[1:],
        "selection": {"a": ref_a, "b": ref_b},
        "perturbation_panels": drift["panels"],
        "perturbation_difference_views": mixed_views[1:],
        "result_groups": [newest["id"], previous["id"]],
    }


def check_perturbation(client: Client) -> dict[str, Any]:
    status, inputs = client.get("/api/perturbation/inputs")
    assert status == 200, inputs
    assert inputs["kind"] == "series", inputs
    model = inputs["models"][0]
    assert model["curves"], "no driver curves in the perturbation panel"
    defaults = {item["name"]: item["value"] for item in model["reference"]}
    assert defaults, "no quiet-reference inputs"

    first = sorted(defaults)[0]
    status, error = client.post(
        "/api/perturbation",
        reference_request(inputs, model["model_id"], {**defaults, first: 1e9}),
    )
    assert status == 400 and "参考值" in str(error.get("error", "")), error

    status, job = client.post(
        "/api/perturbation", reference_request(inputs, model["model_id"], defaults)
    )
    assert status == 202, job
    finished = wait_job(client, job["id"])
    assert finished["status"] == "completed", finished
    result = finished["result"]
    assert image_bytes(result).startswith(PNG_SIGNATURE)
    assert len(result["rows"]) == 1, result["rows"]
    reference_id = str(result["rows"][0][1])
    assert reference_id and reference_id != "未登记", result["rows"]
    assert any("常量驱动" in line for line in result["diagnostics"]), result["diagnostics"]

    # 扰动值持久化后作为时序比较的可选量；此处只有一侧有 Δρ，因此只给叠加曲线。
    status, groups = client.get("/api/library?kind=series")
    assert status == 200 and len(groups["results"]) >= 2, groups
    pair = f"{groups['results'][0]['id']},{groups['results'][1]['id']}"
    status, overlay = client.get(f"/api/series?scale=log&results={pair}&quantity=perturbation")
    assert status == 200, overlay
    assert overlay["mode"] == "perturbation" and overlay["view"] == "overlay", overlay
    assert overlay["curves"] == 1, overlay
    assert overlay["analysis"] is None, overlay["analysis"]
    assert [item["key"] for item in overlay["views"]] == ["overlay"], overlay["views"]
    quantities = {item["key"]: item["available"] for item in overlay["quantities"]}
    assert quantities == {"density": True, "perturbation": True}, quantities
    assert any("参考运行" in line for line in overlay["diagnostics"]), overlay["diagnostics"]
    assert any("没有可用的扰动值" in line for line in overlay["diagnostics"]), overlay[
        "diagnostics"
    ]
    assert image_bytes(overlay).startswith(PNG_SIGNATURE)
    return {
        "model": model["model_id"],
        "drivers": sorted(defaults),
        "reference_run_id": reference_id,
        "series_perturbation_curves": overlay["curves"],
    }


def check_export(client: Client, directory: Path) -> dict[str, Any]:
    status, job = client.post("/api/simulation", grid_payload())
    assert status == 202, job
    assert wait_job(client, job["id"])["status"] == "completed"
    status, job = client.post("/api/export", {"directory": str(directory)})
    assert status == 202, job
    exported = wait_job(client, job["id"])
    assert exported["status"] == "completed", exported
    bundle = Path(exported["result"]["path"])
    assert bundle.is_dir(), bundle
    on_disk = sorted(path.name for path in bundle.iterdir())
    assert "summary.json" in on_disk
    assert exported["result"]["count"] == len(on_disk) - 1, exported["result"]
    return {"bundle": str(bundle), "files": len(on_disk)}


def check_history(client: Client, grid: dict[str, Any]) -> dict[str, Any]:
    status, history = client.get(f"/api/history?task={grid['task_id']}")
    assert status == 200, history
    assert {row["run_id"] for row in history["runs"]} == set(grid["run_ids"])

    status, details = client.post("/api/history/details", {"run_ids": grid["run_ids"]})
    assert status == 200 and len(details["details"]) == 2, details

    status, job = client.post("/api/history/open", {"run_ids": grid["run_ids"]})
    assert status == 202, job
    opened = wait_job(client, job["id"])
    assert opened["status"] == "completed", opened
    assert [item["run_id"] for item in opened["result"]["fields"]] == grid["run_ids"]

    status, job = client.post("/api/history/rerun", {"run_ids": grid["run_ids"]})
    assert status == 202, job
    replayed = wait_job(client, job["id"])
    assert replayed["status"] == "completed", replayed
    assert [record["status"] for record in replayed["result"]["records"]] == [
        "cache_hit",
        "cache_hit",
    ], replayed["result"]["records"]
    return {"runs": len(history["runs"]), "rerun": "cache_hit"}


def check_preferences(client: Client, preferences: Path) -> dict[str, Any]:
    status, updated = client.post(
        "/api/settings", {"auto_sync": True, "model": "synthetic-b", "enabled": False}
    )
    assert status == 200, updated
    assert updated["auto_sync"] is True
    assert "synthetic-b" in updated["disabled_models"]
    stored = json.loads(preferences.read_text())
    assert stored["database_auto_sync"] is True
    assert "synthetic-b" in stored["disabled_models"]
    status, restored = client.post(
        "/api/settings", {"auto_sync": False, "model": "synthetic-b", "enabled": True}
    )
    assert status == 200 and "synthetic-b" not in restored["disabled_models"], restored
    return {"file": str(preferences), "disabled_after_toggle": ["synthetic-b"]}


def check_reopen(root: Path, preferences: Path, run_ids: list[str]) -> dict[str, Any]:
    """A fresh process-equivalent console must rebuild the maps from the cache."""
    console = open_console(root, preferences)
    try:
        status, job = console.client.post("/api/history/open", {"run_ids": run_ids})
        assert status == 202, job
        opened = wait_job(console.client, job["id"])
        assert opened["status"] == "completed", opened
        status, view = console.client.get("/api/map?page=grid&view=both")
        assert status == 200 and len(view["axes"]) == 2, view
    finally:
        console.stop()
    return {"reopened": len(run_ids)}


def check_live_workspace(root: Path) -> dict[str, Any]:
    """Query the model registry, overview and history on an isolated workspace copy."""
    with ExitStack() as stack:
        directory = stack.enter_context(tempfile.TemporaryDirectory())
        console = open_console(root, Path(directory) / "live-preferences.json", synthetic=False)
        stack.callback(console.stop)
        status, bootstrap = console.client.get("/api/bootstrap")
        assert status == 200, bootstrap
        status, overview = console.client.get("/api/overview")
        assert status == 200, overview
        status, history = console.client.get("/api/history")
        assert status == 200, history
        return {
            "models": [model["id"] for model in bootstrap["models"]],
            "runs": len(history["runs"]),
            "warnings": len(overview.get("warnings", [])),
        }


# --------------------------------------------------------------------------- driver


@dataclass
class Report:
    checks: dict[str, Any] = field(default_factory=dict)
    failures: dict[str, str] = field(default_factory=dict)

    def run(self, name: str, action: Callable[[], Any]) -> None:
        started = time.perf_counter()
        try:
            payload = action()
        except Exception as error:  # noqa: BLE001 - acceptance must report, not crash
            self.failures[name] = f"{type(error).__name__}: {error}"
            print(f"FAIL {name}: {type(error).__name__}: {error}", file=sys.stderr)
            return
        self.checks[name] = {
            "seconds": round(time.perf_counter() - started, 3),
            "result": payload,
        }
        print(f"ok   {name}")


def environment() -> dict[str, Any]:
    try:
        package = version("thermodensity-studio")
    except PackageNotFoundError:
        package = "unknown"
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "package_version": package,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workdir",
        type=Path,
        default=None,
        help="parent directory for a new synthetic workspace (defaults to the system temp dir)",
    )
    parser.add_argument("--json", type=Path, default=None, help="write the report here")
    parser.add_argument(
        "--data-root",
        type=Path,
        default=None,
        help="isolated data root copy for extra checks (opening may modify the database)",
    )
    parser.add_argument(
        "--clean", action="store_true", help="remove only the generated workspace when finished"
    )
    arguments = parser.parse_args()

    if arguments.workdir is not None:
        arguments.workdir.mkdir(parents=True, exist_ok=True)
    report = Report()
    grid: dict[str, Any] = {}
    with ExitStack() as stack:
        prefix = "thermodensity-acceptance-"
        if arguments.clean:
            directory = stack.enter_context(
                tempfile.TemporaryDirectory(prefix=prefix, dir=arguments.workdir)
            )
        else:
            directory = tempfile.mkdtemp(prefix=prefix, dir=arguments.workdir)
        scratch = Path(directory).resolve()
        root = scratch / "data"
        preferences = scratch / "preferences.json"
        console = open_console(root, preferences)
        stack.callback(console.stop)
        report.run("document", lambda: check_document(console.client))
        report.run("host_guard", lambda: check_host_guard(console.client))
        report.run("bootstrap", lambda: check_bootstrap(console.client, root))

        def grid_step() -> Any:
            grid.update(check_grid_workflow(console.client, root))
            return {
                "cells_per_model": grid["cells_per_model"],
                "sample": grid["sample"],
                "difference_views": grid["difference_views"],
                "deviation_rows": grid["deviation_rows"],
            }

        report.run("grid_workflow", grid_step)
        report.run("series_workflow", lambda: check_series_workflow(console.client))
        report.run("perturbation", lambda: check_perturbation(console.client))
        report.run("section_workflow", lambda: check_section_workflow(console.client))
        report.run("export", lambda: check_export(console.client, scratch / "exports"))
        if grid:
            report.run("history", lambda: check_history(console.client, grid))
        report.run("preferences", lambda: check_preferences(console.client, preferences))
        if grid:
            report.run(
                "reopen",
                lambda: check_reopen(root, preferences, grid["run_ids"]),
            )
        report.run("shutdown", lambda: shutdown(console))

    if arguments.data_root is not None:
        report.run("live_workspace", lambda: check_live_workspace(arguments.data_root))

    summary = {
        "environment": environment(),
        "synthetic_root": str(root),
        "checks": report.checks,
        "failures": report.failures,
        "status": "failed" if report.failures else "passed",
    }
    rendered = json.dumps(summary, indent=2, ensure_ascii=False)
    if arguments.json is not None:
        arguments.json.parent.mkdir(parents=True, exist_ok=True)
        arguments.json.write_text(rendered + "\n")
    print(rendered)
    return 1 if report.failures else 0


def shutdown(console: Console) -> dict[str, Any]:
    """The console must stop its own server when the user closes the page."""
    status, body = console.client.post("/api/shutdown")
    assert status == 200 and body["ok"] is True, body
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if not console.thread.is_alive():
            console.server.server_close()
            console.state.close()
            return {"thread_alive": False}
        time.sleep(0.05)
    raise AssertionError("server thread still alive after /api/shutdown")


if __name__ == "__main__":
    raise SystemExit(main())
