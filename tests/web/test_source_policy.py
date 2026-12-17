"""Source-specific database policy. Never run a live transport or native kernel."""

from dataclasses import replace
from functools import partial
from threading import Event
from unittest.mock import Mock

import pytest
from conftest import grid_payload, wait_job

from thermodensity.core.exceptions import DriverError
from thermodensity.core.operation import report_operation, wait_before_retry
from thermodensity.models.tmd_resnet.runtime import Runtime


@pytest.fixture
def offline(console_factory, monkeypatch):
    monkeypatch.setattr(Runtime, "availability", lambda self: None)
    routes = {}
    for name in ("gfz", "omni"):
        callback = Mock(side_effect=DriverError(f"synthetic stop at {name}"))
        monkeypatch.setattr(f"thermodensity.services.model_service.{name}_sync", callback)
        routes[name] = callback
    return console_factory(synthetic=False), routes


@pytest.mark.parametrize("model,source", [("nrlmsis21", "gfz"), ("tmd_resnet", "omni")])
def test_missing_data_no_online_route_when_disabled(offline, tmp_path, model, source):
    console, routes = offline
    client = console.client
    payload = grid_payload(models=[{"model": model, "mode": "database"}], synchronize=True)
    for i, enabled in enumerate((True, False, False, True)):
        if i == 2:
            assert client.post("/api/workspace", {"data_root": str(tmp_path / "new")})[0] == 200
        else:
            assert client.post("/api/settings", dict(source=source, enabled=enabled))[0] == 200
        routes[source].reset_mock()
        code, job = client.post("/api/simulation", payload)
        assert code == 202, job
        done = wait_job(client, job["id"])
        assert done["status"] == "failed" and done["error"]
        assert routes[source].called is enabled
        if not enabled:
            assert "synthetic stop" not in done["error"]
    for key, mock in routes.items():
        if key != source:
            mock.assert_not_called()


@pytest.mark.parametrize("disabled", ["gfz", "omni", "set"])
def test_each_output_consults_its_own_provider_and_global_preferences(offline, disabled):
    console, _ = offline
    state = console.state
    state.preferences.set_enabled("sources", disabled, False)
    span = {"end": "2025-01-01T13:00:00Z", "step_hours": 1}
    for output, build in (
        ("global_grid", state._grid_requests),
        ("time_series", state._series_requests),
        ("latitude_time", partial(state._section_requests, output="latitude_time")),
        ("longitude_time", partial(state._section_requests, output="longitude_time")),
    ):
        models = [dict(model=m, mode="database") for m in ["nrlmsis21", "tmd_resnet"]]
        payload = grid_payload(
            models=models,
            output=output,
            series=dict(span, latitude=1, longitude=2),
            section=dict(span, fixed=0, resolution_deg=5),
            synchronize=True,
        )
        assert [r.synchronize for r in build(payload)] == [disabled != "gfz", disabled != "omni"]
        assert not any(r.synchronize for r in build(dict(payload, synchronize=False)))
    state.preferences.set_auto_sync(False)
    assert not any(r.synchronize for r in state._grid_requests(payload))


@pytest.mark.parametrize("disabled", ["gfz", "omni"])
def test_rerun_restricts_each_original_request_independently(offline, monkeypatch, disabled):
    console, _ = offline
    state = console.state
    payload = grid_payload(
        models=[dict(model=m, mode="database") for m in ["nrlmsis21", "tmd_resnet"]],
        synchronize=True,
    )
    jobs = state._grid_requests(payload)
    state.preferences.set_enabled("sources", disabled, False)
    monkeypatch.setattr(state, "select_runs", lambda _: ["synthetic"])
    monkeypatch.setattr(state.workspace.history, "prepare_rerun", lambda ids: (jobs, {}, {}))

    def capture(requests, *args):
        return {"policy": [j.synchronize for j in requests]}

    monkeypatch.setattr(state, "_execute_grid", capture)
    for expected in ([disabled != "gfz", disabled != "omni"], [False, False]):
        ticket = state.start_history_rerun([])
        finished = wait_job(console.client, ticket["id"])
        assert finished["result"]["policy"] == expected
        jobs = [replace(j, synchronize=False) for j in jobs]


@pytest.mark.parametrize("model,source", [("nrlmsis21", "gfz"), ("tmd_resnet", "omni")])
def test_orbit_prepare_obeys_workspace_policy(offline, orbit_request, model, source):
    console, routes = offline
    payload = orbit_request.model_dump(mode="json")
    payload["end"] = "2025-01-01T00:01:00Z"
    payload["output_step_s"] = 30
    payload["forces"]["drag"] = True
    payload["environment"].update(
        kind="model",
        scenario="historical",
        model=model,
        driver_mode="database",
        density_kg_m3=None,
        synchronize=True,
    )
    for global_sync, enabled, requested in [
        (True, True, True),
        (False, True, True),
        (True, False, True),
        (True, True, False),
    ]:
        routes[source].reset_mock()
        console.state.preferences.set_auto_sync(global_sync)
        console.state.preferences.set_enabled("sources", source, enabled)
        payload["environment"]["synchronize"] = requested
        code, job = console.client.post("/api/orbit/validate", payload)
        assert code == 202, job
        done = wait_job(console.client, job["id"])
        assert done["status"] == "failed" and done["error"]
        assert routes[source].called is (global_sync and enabled and requested), done["error"]


@pytest.mark.parametrize("endpoint", ["validate", "run"])
def test_orbit_cancel_interrupts_driver_retry(offline, orbit_request, endpoint):
    console, routes = offline
    payload = orbit_request.model_dump(mode="json")
    payload["forces"]["drag"] = True
    payload["environment"].update(
        kind="model",
        scenario="historical",
        model="nrlmsis21",
        driver_mode="database",
        density_kg_m3=None,
        synchronize=True,
    )
    started, release = Event(), Event()

    def synthetic_retry(*args, **kwargs):
        report_operation("合成驱动重试")
        started.set()
        assert release.wait(5)
        wait_before_retry(5, lambda seconds: None)
        raise DriverError("取消后不应继续请求")

    routes["gfz"].side_effect = synthetic_retry
    client = console.client
    code, job = client.post(f"/api/orbit/{endpoint}", payload)
    assert code == 202, job
    try:
        assert started.wait(5)
        assert client.post("/api/job/cancel", {"id": job["id"]})[0] == 200
    finally:
        release.set()
    done = wait_job(client, job["id"], timeout=3)
    assert done["status"] == "cancelled" and "合成驱动重试" in done["log"], done
    assert client.get("/api/orbit/history")[1]["runs"] == []
