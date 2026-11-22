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
