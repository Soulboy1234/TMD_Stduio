"""Shared synthetic workspace and live loopback server for console tests."""

import base64
import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from threading import Thread
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

import httpx
import pytest

from thermodensity.core.config import AppSettings
from thermodensity.core.schemas import (
    DensityField,
    DriverInterpolation,
    DriverMode,
    SimulationRequest,
)
from thermodensity.models.base import DriverRequirement, ModelMetadata, ValidationReport
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.registry import ModelRegistry
from thermodensity.services.desktop_workspace import DesktopWorkspace
from thermodensity.web.preferences import Preferences
from thermodensity.web.server import create_server
from thermodensity.web.state import StudioState

TIME = "2025-01-01T12:00:00Z"


class ExampleAdapter:
    def __init__(
        self,
        name: str,
        delay: float = 0.02,
        interpolations: tuple[DriverInterpolation, ...] = (DriverInterpolation.STEP,),
        options: dict[str, tuple[str, ...]] | None = None,
    ) -> None:
        self.calls = 0
        self.fail = False
        self.warnings: tuple[str, ...] = ()
        self.delay = delay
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
            driver_interpolations=interpolations,
            model_options=options or {},
        )

    def get_metadata(self) -> ModelMetadata:
        return self.metadata

    def calculate(self, request: SimulationRequest, drivers: Any) -> DensityField:
        self.calls += 1
        time.sleep(self.delay)
        if self.fail:
            raise ValueError("simulated kernel error")
        return DensityField(
            request,
            "1",
            1.0e-12
            + request.latitude_deg * 1.0e-15
            + request.longitude_deg * 1.0e-16
            + drivers.values["flux"] * 1.0e-16,
        )

    def validate_inputs(self, request: SimulationRequest, drivers: Any) -> ValidationReport:
        return ValidationReport(warnings=self.warnings)


class RecordedProvider:
    def __init__(self, flux: float, modes: list[DriverMode]) -> None:
        self.flux = flux
        self.modes = modes

    def resolve(self, request: SimulationRequest, metadata: ModelMetadata) -> Any:
        from dataclasses import replace

        self.modes.append(request.driver_mode)
        manual = SimulationRequest(
            model=request.model,
            time=request.time_utc,
            altitude_km=request.altitude_km,
            latitude=request.latitude_deg,
            longitude=request.longitude_deg,
            driver_mode=DriverMode.MANUAL,
        )
        resolved = DriverResolver({}).resolve(
            metadata,
            manual,
            {"flux": ManualValue(self.flux, "sfu", request.time_utc)},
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

    def get_raw(self, path: str) -> tuple[int, str, str]:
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


@pytest.fixture
def console_factory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., Console]:
    created: list[Console] = []
    monkeypatch.delenv("THERMODENSITY_DATA_ROOT", raising=False)

    def build(
        settings: AppSettings | None = None,
        *,
        synthetic: bool = True,
        adapters: Sequence[ExampleAdapter] | None = None,
    ) -> Console:
        selected = settings or AppSettings(data_root=tmp_path / f"data-{uuid4().hex}")
        workspace = DesktopWorkspace.open(selected)
        if synthetic:
            items = list(adapters or (ExampleAdapter("first"), ExampleAdapter("second")))
            modes: list[DriverMode] = []
            workspace.simulation.models.registry = ModelRegistry(items)
            providers: dict[tuple[str, DriverMode], RecordedProvider] = {}
            for index, adapter in enumerate(items):
                for mode in adapter.metadata.supported_driver_modes:
                    if mode == DriverMode.MANUAL:
                        continue
                    providers[(adapter.metadata.model_id, mode)] = RecordedProvider(
                        10 * (index + 1), modes
                    )
            workspace.simulation.models.resolver = DriverResolver(providers)
            workspace.simulation.models.resolver.modes = modes  # type: ignore[attr-defined]
        preferences = Preferences(
            tmp_path / f"prefs-{uuid4().hex}.json",
            base_dir=tmp_path,
        )
        state = StudioState(workspace.settings, preferences, workspace)
        server = create_server(state, "127.0.0.1", 0)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        console = Console(Client(f"http://127.0.0.1:{server.server_port}"), state, server, thread)
        created.append(console)
        return console

    yield build
    for console in created:
        if console.thread.is_alive():
            view = console.state.job_view()
            if view and view["status"] == "running":
                console.state.cancel_job(view["id"])
                wait_job(console.client, view["id"], timeout=10)
            console.stop()


def perturbation_source(client: Client, model: str) -> dict[str, str]:
    """Bind a single-client test to the panel's actual group and source run."""
    status, panel = client.get("/api/perturbation/inputs")
    assert status == 200, panel
    field = next(item for item in panel["models"] if item["model_id"] == model)
    return {
        "workspace_id": panel["workspace_id"],
        "result_id": panel["result_id"],
        "run_id": field["run_id"],
    }


def wait_job(client: Client, job_id: str, timeout: float = 30) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, body = client.get(f"/api/job?id={job_id}")
        assert status == 200, body
        job = body["job"]
        if job is None:
            raise AssertionError("job disappeared")
        if job["status"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError("console job did not finish")


def upload_csv(
    client: Client, raw: bytes, model: str = "first", filename: str = "test.csv"
) -> dict[str, str]:
    key = ""
    for offset in range(0, len(raw), 32):
        code, r = client.post(
            "/api/manual/import",
            {
                "filename": filename,
                "total": len(raw),
                "offset": offset,
                "upload": key,
                "content_base64": base64.b64encode(raw[offset : offset + 32]).decode(),
            },
        )
        assert code == 200, r
        key = r["upload"]
    assert r["sha256"] == sha256(raw).hexdigest()
    return dict(model=model, upload=key, sha256=r["sha256"])


def upload_flux(
    client: Client,
    stamps: Sequence[str],
    flux: float = 10,
    model: str = "first",
    filename: str = "drivers.csv",
    unit: str = "sfu",
) -> dict[str, str]:
    csv = f"time_utc,flux ({unit})\n" + "".join(f"{t},{flux}\n" for t in stamps)
    return upload_csv(client, csv.encode(), model, filename)


def grid_payload(
    *,
    models: list[dict[str, Any]] | None = None,
    output: str = "global_grid",
    **extra: Any,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "output": output,
        "time": TIME,
        "altitude_km": 400,
        "resolution_deg": 5,
        "models": models
        or [
            {"model": "first", "mode": "database", "options": {}},
            {"model": "second", "mode": "automatic", "options": {}},
        ],
        "synchronize": False,
        "quality": {
            "allow_provisional": True,
            "allow_unknown": True,
            "allow_interpolated": False,
            "allow_predicted": False,
        },
    }
    payload.update(extra)
    return payload


def mock_http(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response],
) -> list[httpx.Request]:
    calls: list[httpx.Request] = []
    original = httpx.Client

    def request(record: httpx.Request) -> httpx.Response:
        calls.append(record)
        return handler(record)

    monkeypatch.setattr(
        "thermodensity.services.desktop_data.httpx.Client",
        lambda **kwargs: original(transport=httpx.MockTransport(request), **kwargs),
    )
    return calls
