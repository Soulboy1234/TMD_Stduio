"""Offline two-tab regressions for saved synthetic time-dependent results."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest
from conftest import Console, grid_payload, wait_job


def simulate(console: Console, output: str, day: int) -> dict[str, Any]:
    date = f"2025-01-{day:02d}"
    kind = "series" if output == "time_series" else "section"
    window = {"end": f"{date}T0{day * 2}:00:00Z", "step_hours": 1}
    if kind == "section":
        window.update(fixed=10, resolution_deg=5)
    payload = grid_payload(output=output, time=f"{date}T00:00:00Z", **{kind: window})
    status, job = console.client.post("/api/simulation", payload)
    assert status == 202
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    status, listing = console.client.get(f"/api/library?kind={kind}")
    assert status == 200
    group = listing["results"][0]
    assert finished["result"]["result_id"] == group["id"]
    assert finished["result"]["workspace_id"] == listing["workspace_id"]
    return {
        "workspace_id": listing["workspace_id"],
        "result_id": group["id"],
        "run_ids": ",".join(field["run_id"] for field in group["models"]),
    }


def request(selection: dict[str, Any], flux: int) -> dict[str, Any]:
    payload = selection.copy()
    payload["run_id"] = payload.pop("run_ids").split(",")[0]
    return {**payload, "model": "first", "reference": {"flux": flux}}


def compute(console: Console, selection: dict[str, Any], flux: int) -> str:
    status, job = console.client.post("/api/perturbation", request(selection, flux))
    assert status == 202, job
    finished = wait_job(console.client, job["id"])
    assert finished["status"] == "completed", finished
    result = finished["result"]
    assert result["result_id"] == selection["result_id"]
    assert result["workspace_id"] == selection["workspace_id"]
    assert result["run_id"] == request(selection, flux)["run_id"]
    assert any(f"flux={flux}" in line for line in result["diagnostics"])
    return str(result["rows"][0][1])


def saved_bytes(directory: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in directory.iterdir() if path.is_file()}


@pytest.mark.parametrize("output", ["time_series", "latitude_time", "longitude_time"])
def test_two_time_groups_keep_their_own_reference(
    console_factory: Callable[..., Console], output: str
) -> None:
    console = console_factory()
    kind = "series" if output == "time_series" else "section"
    a = simulate(console, output, 1)
    b = simulate(console, output, 2)
    reference_b = compute(console, b, 9)
    directory = console.state.settings.data_root / "perturbations"
    before = saved_bytes(directory)
    assert any(key.endswith(".json") for key in before)
    assert any(key.endswith(".npy") for key in before)
    reference_a = compute(console, a, 2)
    after = saved_bytes(directory)
    for name, data in before.items():
        assert after[name] == data, name
    manifests = [json.loads(data) for name, data in after.items() if name.endswith(".json")]
    assert {m["source_run_id"]: m["reference_run_id"] for m in manifests} == {
        request(a, 2)["run_id"]: reference_a,
        request(b, 9)["run_id"]: reference_b,
    }
    assert console.client.get(f"/api/library?kind={kind}")[1]["current_id"] == b["result_id"]
    for day, selection, reference in [(1, a, reference_a), (2, b, reference_b)]:
        console.state.perturbations.clear()
        query = urlencode(selection)
        status, chart = console.client.get(f"/api/{kind}?{query}")
        assert status == 200 and f"2025-01-0{day}" in chart["diagnostics"][0]
        status, inputs = console.client.get(f"/api/perturbation/inputs?{query}")
        assert status == 200 and inputs["window"]["samples"] == day * 2 + 1
        assert inputs["result"]["rows"][0][1] == reference
        assert ",".join(model["run_id"] for model in inputs["models"]) == selection["run_ids"]


def test_reject_incomplete_mixed_or_expired_selection_without_starting_a_job(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    client = console.client
    a = simulate(console, "time_series", 1)
    b = simulate(console, "latitude_time", 2)
    initial = client.get("/api/job")[1]["job"]["id"]
    valid = request(a, 2)
    invalid = [
        {"model": "first", "reference": {"flux": 2}},
        {**valid, "model": "second"},
        {**valid, "run_id": None},
        {**valid, "result_id": b["result_id"]},
        {**valid, "workspace_id": "expired"},
        *(
            {k: v for k, v in valid.items() if k != key}
            for key in ("workspace_id", "run_id", "result_id")
        ),
    ]
    for payload in invalid:
        status, body = client.post("/api/perturbation", payload)
        assert status in (400, 409), body
    for selection in ({"result_id": a["result_id"]}, {**a, "run_ids": b["run_ids"]}):
        for endpoint in ("series", "section", "perturbation/inputs"):
            assert client.get(f"/api/{endpoint}?{urlencode(selection)}")[0] in (400, 409)
    assert client.get("/api/series?result_id=")[0] == 409
    assert client.get(f"/api/series?{urlencode(b)}")[0] in (400, 409)
    assert client.get(f"/api/section?{urlencode(a)}")[0] in (400, 409)
    assert client.post("/api/results/delete", {"result_ids": [a["result_id"]]})[0] == 200
    assert client.post("/api/perturbation", valid)[0] == 409
    assert client.get("/api/job")[1]["job"]["id"] == initial
    assert not list((console.state.settings.data_root / "perturbations").glob("*"))
    assert all(row["driver_mode"] != "manual" for row in client.get("/api/history")[1]["runs"])


def test_old_tab_cannot_write_after_reopening_same_root(
    console_factory: Callable[..., Console],
) -> None:
    console = console_factory()
    selection = simulate(console, "time_series", 1)
    root = console.state.settings.data_root
    for target in (root.with_name("other"), root):
        assert console.client.post("/api/workspace", {"data_root": str(target)})[0] == 200
    status, body = console.client.post("/api/perturbation", request(selection, 2))
    assert status == 409 and "工作区" in body["error"]
    assert console.client.get(f"/api/perturbation/inputs?{urlencode(selection)}")[0] == 409
    assert not list((root / "perturbations").glob("*"))


def test_failed_recompute_keeps_both_groups_after_restore(console_factory, monkeypatch, tmp_path):
    """One tab fails to publish while the other tab owns the current group."""
    import errno

    from thermodensity.services.backup_service import create_backup, restore_backup

    console = console_factory()
    a = simulate(console, "time_series", 1)
    b = simulate(console, "longitude_time", 2)
    original = [(a, compute(console, a, 1)), (b, compute(console, b, 9))]
    root = console.state.settings.data_root
    directory = root / "perturbations"
    before = saved_bytes(directory)
    replace = Path.replace

    def disk_full(path, destination):
        if destination.parent == directory and destination.suffix == ".json":
            raise OSError(errno.ENOSPC, "synthetic disk full")
        return replace(path, destination)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", disk_full)
        status, job = console.client.post("/api/perturbation", request(a, 2))
        assert status == 202
        done = wait_job(console.client, job["id"])
        assert done["status"] == "completed"
        assert done["result"]["result_id"] == a["result_id"]
        assert "仅本次会话" in str(done["result"]["diagnostics"])
    assert saved_bytes(directory) == before
    console.stop()

    snapshot, copy = tmp_path / "snapshot", tmp_path / "recovered"
    create_backup(root, snapshot)
    restore_backup(snapshot, copy)
    assert saved_bytes(copy / "perturbations") == before
    reopened = console_factory(
        settings=console.state.settings.model_copy(update={"data_root": copy})
    )
    workspace = reopened.client.get("/api/bootstrap")[1]["workspace_id"]
    for selected, reference in original:
        query = urlencode({**selected, "workspace_id": workspace})
        code, panel = reopened.client.get(f"/api/perturbation/inputs?{query}")
        assert code == 200 and panel["result"]["rows"][0][1] == reference
