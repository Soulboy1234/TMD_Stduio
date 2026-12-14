"""Synthetic HTTP jobs blocked on either side of the publication boundary."""

from threading import Event

import pytest
from conftest import grid_payload, wait_job

from thermodensity.services import export_service


@pytest.mark.parametrize("committing", [False, True])
def test_export_cancellation_boundary(console_factory, tmp_path, monkeypatch, committing):
    console = console_factory()
    client = console.client
    _, job = client.post("/api/simulation", grid_payload())
    assert wait_job(client, job["id"])["status"] == "completed"
    history = console.state.workspace.export.history
    target, func = (history, "add_artifacts") if committing else (export_service, "write_table")
    original = getattr(target, func)
    entered, resume = Event(), Event()

    def blocked(*args, **kwargs):
        entered.set()
        assert resume.wait(15)
        return original(*args, **kwargs)

    monkeypatch.setattr(target, func, blocked)
    directory = tmp_path / "output"
    code, job = client.post("/api/export", {"directory": str(directory)})
    assert code == 202
    try:
        assert entered.wait(15)
        code, _ = client.post("/api/job/cancel", {"id": job["id"]})
    finally:
        resume.set()
    result = wait_job(client, job["id"])
    assert code == (409 if committing else 200)
    assert result["status"] == ("completed" if committing else "cancelled")
    assert len(list(directory.iterdir())) == int(committing)
    for field in console.state.grid.fields:
        assert bool(history.get(field.run_id)["artifacts"]) == committing
