"""Exercise workspace leases in real, independently scheduled interpreters."""

import subprocess
import sys
from pathlib import Path

import pytest

from thermodensity.core.exceptions import StorageError
from thermodensity.core.workspace_lock import workspace_lock
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.types import TimeWindow, parse_utc


def test_process_exit_releases_workspace_and_recovers_download(tmp_path: Path) -> None:
    root = tmp_path / "shared"
    path = root / "db" / "thermodensity.duckdb"
    actor = """
import sys
from pathlib import Path
from threading import Event
from thermodensity.core.workspace_lock import workspace_lock
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.types import TimeWindow, parse_utc
root = Path(sys.argv[1])
repo = ObservationRepository(root / "db" / "thermodensity.duckdb")
start = parse_utc("2025-01-01T00:00:00Z")
window = TimeWindow(start, parse_utc("2025-01-02T00:00:00Z"))
with workspace_lock(root):
    repo.start_job(GfzProvider().products[2], window, start)
    print("ready", flush=True)
    Event().wait(60)
"""
    process = subprocess.Popen(
        [sys.executable, "-c", actor, str(root)], stdout=subprocess.PIPE, text=True
    )
    try:
        assert process.stdout is not None
        assert process.stdout.readline().strip() == "ready"
        with pytest.raises(StorageError, match="another ThermoDensity process"):
            ObservationRepository(path)
        alternative = ObservationRepository(tmp_path / "separate" / "db" / path.name)
        assert alternative.download_jobs().empty
    finally:
        process.kill()
        process.communicate(timeout=10)

    restored = ObservationRepository(path)
    assert restored.download_jobs(status="interrupted").status.tolist() == ["interrupted"]
    start, end = map(parse_utc, ("2025-01-01T00:00:00Z", "2025-01-02T00:00:00Z"))
    assert restored.query(TimeWindow(start, end)).empty
    with workspace_lock(root):
        assert restored.download_jobs(status="running").empty


_GRID_ACTOR = """
import json
import os
import sys
from pathlib import Path
from threading import Event
from thermodensity.core.exceptions import StorageError
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.services.export_service import GridExportService
from thermodensity.services.simulation_service import SimulationService

root, mode = Path(sys.argv[1]), sys.argv[2]
stamp = "2025-01-01T12:00:00Z"
date = "2025-01-01T00:00:00Z"
request = GridRequest("nrlmsis21", stamp, 400, GlobalGrid(5), driver_mode="manual",
                      model_options={"geomagnetic_activity": "daily"})
manual = {"nrlmsis21": {
    "F10.7": ManualValue(150, "sfu", "2024-12-31T00:00:00Z"),
    "F10.7_81d": ManualValue(150, "sfu", date),
    "Ap": ManualValue(8, "index", date),
}}
try:
    service = SimulationService.from_config(data_root=root)
except StorageError as error:
    print(error, file=sys.stderr)
    sys.exit(2)

if mode == "cache-published":
    service._record_completed = lambda *args: os._exit(43)
if mode == "export-published":
    service.history.add_artifacts = lambda *args: os._exit(44)
if mode == "export-registered":
    register = service.history.add_artifacts
    def saved(artifacts):
        register(artifacts)
        os._exit(45)
    service.history.add_artifacts = saved

def progress(update):
    if mode == "pause" and update.stage == "computing" and update.completed == 0:
        print("ready", flush=True)
        while not (root / "continue").exists():
            Event().wait(0.025)
    if mode == "cache-staged" and update.stage == "publishing":
        from thermodensity.compute import cache
        checksum = cache.file_sha256
        def stopped(path):
            checksum(path)
            os._exit(42)
        cache.file_sha256 = stopped

field, = service.run([request], manual, progress=progress)
if mode.startswith("export-"):
    GridExportService(service.history).export([field], root / "exports")
print(json.dumps({"run": field.run_id, "status": service.history.get(field.run_id)["status"]}))
"""


def _grid_child(root: Path, mode: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", _GRID_ACTOR, str(root), mode],
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_same_grid_key_across_processes(tmp_path: Path) -> None:
    first = subprocess.Popen(
        [sys.executable, "-c", _GRID_ACTOR, str(tmp_path), "pause"],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert first.stdout is not None
        assert first.stdout.readline().strip() == "ready"
        rejected = _grid_child(tmp_path, "run")
        assert rejected.returncode == 2 and "Data root is busy" in rejected.stderr
        (tmp_path / "continue").touch()
        output, _ = first.communicate(timeout=30)
        assert first.returncode == 0 and '"status": "success"' in output
        repeat = _grid_child(tmp_path, "run")
        assert repeat.returncode == 0 and '"status": "cache_hit"' in repeat.stdout
        assert len(list((tmp_path / "cache" / "model_results").glob("*.npz"))) == 1
    finally:
        if first.poll() is None:
            first.kill()
            first.communicate(timeout=10)


@pytest.mark.parametrize("phase,exitcode", [("cache-staged", 42), ("cache-published", 43)])
def test_recover_unregistered_cache(tmp_path: Path, phase: str, exitcode: int) -> None:
    from thermodensity.services.simulation_service import SimulationService

    stopped = _grid_child(tmp_path, phase)
    assert stopped.returncode == exitcode, stopped.stderr
    cache = tmp_path / "cache" / "model_results"
    user_file = cache / "unrelated.tmp"
    user_file.write_text("user file", encoding="utf-8")
    assert SimulationService.from_config(data_root=tmp_path).history.list_runs() == []
    retry = _grid_child(tmp_path, "run")
    assert retry.returncode == 0 and '"status": "success"' in retry.stdout
    assert not list(cache.glob(".thermodensity-grid-*.tmp"))
    assert user_file.read_text(encoding="utf-8") == "user file"


@pytest.mark.parametrize("phase,exitcode", [("export-published", 44), ("export-registered", 45)])
def test_recover_export_registration(tmp_path: Path, phase: str, exitcode: int) -> None:
    from thermodensity.core.files import file_sha256
    from thermodensity.services.simulation_service import SimulationService

    stopped = _grid_child(tmp_path, phase)
    assert stopped.returncode == exitcode, stopped.stderr
    (pending,) = (tmp_path / "exports").glob("grid-*/summary.json.pending")
    assert not pending.with_suffix("").exists()
    service = SimulationService.from_config(data_root=tmp_path)
    run = service.history.list_runs()[0]
    artifacts = service.history.get(str(run["run_id"]))["artifacts"]
    if phase == "export-published":
        assert artifacts == [] and pending.is_file()
    else:
        assert len(artifacts) == 5 and not pending.exists()
        for item in artifacts:
            assert file_sha256(Path(item["path"])) == item["sha256"]


_SYNC_ACTOR = """
import json
import sys
from pathlib import Path
from threading import Event
import httpx
from thermodensity.core.exceptions import StorageError
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService, SyncMode, SyncPolicy
from thermodensity.data.types import TimeWindow, parse_utc

root, scenario = Path(sys.argv[1]), sys.argv[2]
try:
    repo = ObservationRepository(root / "db" / "thermodensity.duckdb")
except StorageError as error:
    print(error, file=sys.stderr)
    sys.exit(2)
provider = GfzProvider()
window = TimeWindow(parse_utc("2025-01-01T00:00:00Z"),
                    parse_utc("2025-01-01T03:00:00Z" if scenario == "hold"
                              else "2025-01-01T06:00:00Z"))
starts = []
def fake(request):
    start = request.url.params["start"]
    starts.append(start)
    if scenario == "hold":
        print("ready", flush=True)
        while not (root / "continue").exists():
            Event().wait(0.025)
    from datetime import timedelta
    step = timedelta(hours=3)
    end = parse_utc(request.url.params["end"])
    times = [stamp for stamp in (window.start, window.start + step)
             if parse_utc(start) <= stamp <= end]
    return httpx.Response(200, json={"datetime": [stamp.isoformat() for stamp in times],
                                    "Kp": [3] * len(times), "status": ["def"] * len(times)})
with httpx.Client(transport=httpx.MockTransport(fake)) as client:
    service = DataSynchronizationService(
        repo, root, client, (provider,), policy=SyncPolicy(min_request_interval=0)
    )
    assert service.synchronize(provider.products[0], window, mode=SyncMode.ONLINE).after.complete
print(json.dumps(starts))
"""


def _sync_child(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", _SYNC_ACTOR, str(root), "overlap"],
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_overlap_sync_only_fetches_remaining_window(tmp_path: Path) -> None:
    first = subprocess.Popen(
        [sys.executable, "-c", _SYNC_ACTOR, str(tmp_path), "hold"],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert first.stdout is not None
        assert first.stdout.readline().strip() == "ready"
        rejected = _sync_child(tmp_path)
        assert rejected.returncode == 2 and "Data root is busy" in rejected.stderr
        (tmp_path / "continue").touch()
        output, _ = first.communicate(timeout=30)
        assert first.returncode == 0 and "T00:00:00" in output
        retry = _sync_child(tmp_path)
        assert retry.returncode == 0 and "T03:00:00" in retry.stdout
        assert "T00:00:00" not in retry.stdout
        repo = ObservationRepository(tmp_path / "db" / "thermodensity.duckdb")
        start, end = map(parse_utc, ("2025-01-01T00:00:00Z", "2025-01-01T06:00:00Z"))
        assert len(repo.query(TimeWindow(start, end), revisions=True)) == 2
    finally:
        if first.poll() is None:
            first.kill()
            first.communicate(timeout=10)


def test_backup_blocks_concurrent_writer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from thermodensity.services import backup_service

    root = tmp_path / "source"
    path = root / "db" / "thermodensity.duckdb"
    repo = ObservationRepository(path)
    copy2 = backup_service.copy2

    def compete(source: Path, target: Path) -> None:
        writer = _sync_child(root)
        assert writer.returncode == 2 and "Data root is busy" in writer.stderr
        copy2(source, target)

    monkeypatch.setattr(backup_service, "copy2", compete)
    snapshot = tmp_path / "snapshot"
    backup_service.create_backup(root, snapshot)
    assert repo.download_jobs().empty
    assert _sync_child(root).returncode == 0
    assert len(repo.download_jobs(status="success")) == 1
    assert backup_service.verify_backup(snapshot).files[0].path == "db/thermodensity.duckdb"
