"""Real HTTP cancellation of synthetic history reads and their publication."""

from threading import Event

import pytest
from conftest import grid_payload, wait_job

from thermodensity.web import state as state_module


def _prepare(console, mode):
    options = {}
    if mode == "series":
        options = dict(
            output="time_series",
            series={"end": "2025-01-01T15:00:00Z", "step_hours": 1, "latitude": 0, "longitude": 0},
        )
    elif mode == "section":
        options = dict(
            output="latitude_time",
            section={
                "end": "2025-01-01T15:00:00Z",
                "step_hours": 1,
                "fixed": 30,
                "resolution_deg": 5,
            },
        )
    client, state = console.client, console.state
    for altitude in (400, 450):
        status, job = client.post("/api/simulation", grid_payload(altitude_km=altitude, **options))
        assert status == 202
        result = wait_job(client, job["id"])
        assert result["status"] == "completed", result["error"]
    current, old = state.library.entries(state.last_output)
    selected = list(old.run_ids if mode == "group" else old.run_ids[:1])
    return current, old, selected


@pytest.mark.parametrize("mode", ["single", "group", "series", "section"])
@pytest.mark.parametrize("phase", ["before", "after", "commit"])
def test_history_open_cancellation_boundary(console_factory, monkeypatch, mode, phase):
    console = console_factory()
    state, client = console.state, console.client
    current, old, ids = _prepare(console, mode)
    history = state.workspace.history
    if phase == "before":
        obj, attr = history, "groups"
    elif phase == "commit":
        obj, attr = state.library, "add"
    elif mode in ("single", "group"):
        obj, attr = history, "open_grid"
    else:
        obj, attr = state_module.StoredSamples, "load"
    original = getattr(obj, attr)
    entered, release = Event(), Event()
    calls = 0

    def blocked(*args, **kwargs):
        nonlocal calls
        calls += 1
        result = original(*args, **kwargs) if phase == "after" else None
        entered.set()
        assert release.wait(12)
        return result if phase == "after" else original(*args, **kwargs)

    monkeypatch.setattr(obj, attr, blocked)
    before = state.library_payload(current.kind)
    status, ticket = client.post("/api/history/open", {"run_ids": ids})
    assert status == 202
    try:
        assert entered.wait(12)
        code, _ = client.post("/api/job/cancel", {"id": ticket["id"]})
    finally:
        release.set()
    result = wait_job(client, ticket["id"])
    if phase == "commit":
        assert code == 409 and result["status"] == "completed"
    else:
        assert code == 200 and result["status"] == "cancelled"
        assert state.last_output == current.kind
        assert getattr(state, current.kind) is current.outcome
        assert state.library_payload(current.kind) == before
        assert result["result"] is None
        if phase == "after" and mode == "group":
            assert calls == 1  # Do not open the remaining grid after cancellation.
        status, retry = client.post("/api/history/open", {"run_ids": ids})
        assert status == 202
        result = wait_job(client, retry["id"])
    assert result["status"] == "completed"
    fields = result["result"]["fields"]
    assert [f["run_id"] for f in fields] == (ids if mode == "single" else list(old.run_ids))
    assert state.library_payload(current.kind)["current_id"] == result["result"]["result_id"]


def test_history_response_failure_keeps_active_group(console_factory, monkeypatch):
    console = console_factory()
    state = console.state
    current, _, ids = _prepare(console, "single")
    before = state.library_payload("grid")

    def fail(*args):
        raise OSError("synthetic preview failed")

    monkeypatch.setattr(state_module, "_field_summary", fail)
    status, ticket = console.client.post("/api/history/open", {"run_ids": ids})
    assert status == 202
    result = wait_job(console.client, ticket["id"])
    assert result["status"] == "failed" and "synthetic preview failed" in result["error"]
    assert state.grid is current.outcome
    assert state.library_payload("grid") == before
