"""Switching roots must publish exactly one workspace and isolate old tabs."""

import errno
from pathlib import Path
from unittest.mock import Mock

import pytest
from conftest import grid_payload, wait_job

from thermodensity.services.desktop_workspace import DesktopWorkspace
from thermodensity.web.preferences import Preferences


@pytest.mark.parametrize("fault", ["read_only", "disk_full", "restore", "open"])
def test_failed_switch_keeps_entire_previous_workspace(
    console_factory, monkeypatch, tmp_path, fault
):
    console = console_factory()
    state, client = console.state, console.client
    prev = state.workspace
    prefs = state.preferences
    prefs.set_data_root(prev.settings.data_root)
    saved = prefs.path.read_bytes()
    _, job = client.post("/api/simulation", grid_payload())
    assert wait_job(client, job["id"])["status"] == "completed"
    original = state.bootstrap()
    group = state.library_payload("grid")["current_id"]
    target = tmp_path / "second"
    opened = []
    opener = DesktopWorkspace.open

    def record_open(settings):
        if fault == "open":
            raise PermissionError("synthetic inaccessible directory")
        candidate = opener(settings)
        opened.append(candidate)
        if fault == "restore":
            monkeypatch.setattr(
                candidate.history, "groups", Mock(side_effect=OSError("broken index"))
            )
        return candidate

    monkeypatch.setattr(DesktopWorkspace, "open", record_open)
    replace = Path.replace

    def publish(self, path):
        if path == prefs.path:
            if fault == "disk_full":
                raise OSError(errno.ENOSPC, "synthetic full disk")
            if fault == "read_only":
                raise PermissionError("synthetic read-only directory")
        return replace(self, path)

    monkeypatch.setattr(Path, "replace", publish)
    status, result = client.post("/api/workspace", {"data_root": str(target)})
    assert status in (400, 500) and result["error"]
    assert state.workspace is prev
    assert prefs.path.read_bytes() == saved
    assert Preferences(prefs.path, base_dir=tmp_path).data_root == prev.settings.data_root
    assert prefs.data_root == prev.settings.data_root
    assert state.workspace_id == original["workspace_id"]
    assert state.job_view()["id"] == job["id"]
    assert state.library_payload("grid")["current_id"] == group
    assert client.get("/api/bootstrap")[1]["data_root"] == str(prev.settings.data_root)
    assert prev.simulation.models._logging_scope is not None
    assert all(d.simulation.models._logging_scope is None for d in opened)


def test_successful_switch_rejects_obsolete_tab_even_after_return(console_factory, tmp_path):
    console = console_factory()
    client = console.client
    initial = console.state.bootstrap()
    old = {"X-Workspace-Id": initial["workspace_id"]}
    code, job = client.post("/api/simulation", grid_payload())
    assert code == 202 and wait_job(client, job["id"])["status"] == "completed"
    for path in [str(tmp_path / "second"), initial["data_root"]]:
        code, entered = client.post("/api/workspace", {"data_root": path})
        assert code == 200 and entered["data_root"] == entered["preferences"]["data_root"] == path
        assert client.get("/api/job")[1]["job"] is None
        assert client.get("/api/overview", old)[0] == 409
        retry = dict(
            source="gfz",
            product_id="Kp",
            mode="offline",
            start="2025-01-01T00:00:00Z",
            end="2025-01-01T03:00:00Z",
        )
        for route, payload in (
            ("sync", retry),
            ("settings", {"auto_sync": False}),
            ("workspace", {"data_root": "unexpected"}),
        ):
            code, result = client._request("POST", "/api/" + route, payload, old)
            assert code == 409 and "工作区" in result["error"]
        assert client.get("/api/job")[1]["job"] is None
        assert console.state.preferences.auto_sync
        assert Preferences(console.state.preferences.path, base_dir=tmp_path).data_root == Path(
            path
        )
    assert not (tmp_path / "unexpected").exists()


@pytest.mark.parametrize(
    "change",
    [
        {},
        {"source": "gfz", "enabeld": False},
        {"source": "gfz"},
        {"model": "first", "auto_sync": True},
        {"enabled": False, "auto_sync": True},
        {"source": None, "enabled": False},
        {"source": "", "enabled": True},
        {"source": " gfz", "enabled": False},
        {"source": "GFZ", "enabled": True},
        {"source": "missing", "enabled": False, "model": "first"},
        {"source": ["gfz"], "enabled": False},
        {"model": None, "enabled": False},
        {"model": {"id": "first"}, "enabled": False},
        {"model": 1, "enabled": False},
        {"model": "missing", "enabled": True, "auto_sync": True},
        {"model": "first ", "enabled": False},
        {"source": "gfz", "enabled": True, "model": []},
        {"source": "gfz", "enabled": True, "auto_sycn": False},
        {"parameter_order": ["Dst"], "models": ["first"]},
        {"source": "gfz", "enabled": "false"},
        {"auto_sync": 0},
        {"model": "first", "enabled": 1},
        {"source": "gfz", "enabled": True, "parameter_order": ["unknown"]},
    ],
)
def test_invalid_settings_cannot_enable_downloads(console_factory, change):
    console = console_factory()
    prefs = console.state.preferences
    prefs.set_enabled("sources", "gfz", False)
    prefs.set_auto_sync(False)
    before = prefs.path.read_bytes()
    snapshot = prefs.as_dict()
    status, error = console.client.post("/api/settings", change)
    assert status == 400 and error["error"]
    assert prefs.as_dict() == snapshot
    assert prefs.path.read_bytes() == before
    assert Preferences(prefs.path, base_dir=prefs.base_dir).as_dict() == snapshot


def test_valid_settings_round_trip_preserves_older_preferences(console_factory):
    console = console_factory()
    prefs = console.state.preferences
    prefs.set_enabled("models", "older-model", False)
    for enabled in (False, True):
        status, result = console.client.post(
            "/api/settings",
            {
                "model": "first",
                "source": "gfz",
                "enabled": enabled,
                "auto_sync": not enabled,
                "parameter_order": ["Dst", "Kp"],
            },
        )
        assert status == 200
        restored = Preferences(prefs.path, base_dir=prefs.base_dir)
        assert result["preferences"] == prefs.as_dict() == restored.as_dict()
        assert restored.disabled("models") == (
            {"older-model"} if enabled else {"older-model", "first"}
        )
        assert restored.disabled("sources") == (set() if enabled else {"gfz"})
        assert restored.auto_sync is not enabled
        assert restored.parameter_order == ("Dst", "Kp")


def test_open_failure_after_model_setup_closes_candidate(console_factory, monkeypatch):
    from thermodensity.services import desktop_workspace as module

    console = console_factory()
    previous = console.state.workspace
    candidate = Mock()
    monkeypatch.setattr(module.ModelService, "from_settings", lambda _: candidate)
    monkeypatch.setattr(module, "SimulationService", Mock(side_effect=OSError("test open")))
    assert console.client.post("/api/workspace", {"data_root": "new"})[0] == 500
    candidate.close.assert_called_once()
    assert console.state.workspace is previous


def test_settings_disk_failure_does_not_change_memory(console_factory, monkeypatch):
    console = console_factory()
    prefs = console.state.preferences
    prefs.set_auto_sync(False)
    before = prefs.path.read_bytes()
    monkeypatch.setattr(prefs, "_write", Mock(side_effect=OSError(errno.ENOSPC, "full")))
    status, result = console.client.post(
        "/api/settings", {"auto_sync": True, "source": "gfz", "enabled": False}
    )
    assert status == 400 and result["error"]
    assert prefs.path.read_bytes() == before
    assert not prefs.auto_sync and not prefs.disabled("sources")


def test_inflight_read_cannot_return_another_workspace(console_factory, tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    console = console_factory()
    state, client = console.state, console.client
    headers = {"X-Workspace-Id": state.workspace_id}
    reading, resume = Event(), Event()
    library = state.library_payload

    def delayed(kind):
        reading.set()
        assert resume.wait(10)
        return library(kind)

    monkeypatch.setattr(state, "library_payload", delayed)
    with ThreadPoolExecutor(max_workers=1) as pool:
        old = pool.submit(client.get, "/api/library?kind=series", headers)
        try:
            assert reading.wait(10)
            assert client.post("/api/workspace", {"data_root": str(tmp_path / "b")})[0] == 200
        finally:
            resume.set()
        status, response = old.result(timeout=10)
    assert status == 409 and "工作区" in response["error"]
    assert "results" not in response
    assert client.get("/api/library?kind=series", {"X-Workspace-Id": state.workspace_id})[0] == 200
