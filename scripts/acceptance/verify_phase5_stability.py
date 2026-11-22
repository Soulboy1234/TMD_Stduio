"""Run repeated offline compute, cancel, export and reopen cycles on macOS."""

import argparse
import json
import logging
import os
import subprocess
from collections import Counter
from pathlib import Path
from threading import active_count
from time import perf_counter

from verify_phase3 import STAMP, rss_bytes

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.core.files import file_sha256
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.result import result_hash
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.services.export_service import GridExportService
from thermodensity.services.history_service import HistoryService
from thermodensity.services.simulation_service import SimulationService
from thermodensity.workers.compute_worker import Progress


def resources() -> dict[str, int]:
    pid = str(os.getpid())
    rss = subprocess.check_output(["/bin/ps", "-o", "rss=", "-p", pid], text=True)
    threads = subprocess.check_output(["/bin/ps", "-M", "-p", pid], text=True)
    files = subprocess.check_output(["/usr/sbin/lsof", "-nP", "-a", "-p", pid, "-Ff"], text=True)
    return {
        "rss_bytes": int(rss.strip()) * 1024,
        "peak_rss_bytes": rss_bytes(),
        "python_threads": active_count(),
        "native_threads": len(threads.splitlines()) - 1,
        "file_descriptors": sum(line[1:2].isdigit() for line in files.splitlines()),
    }


def cycle(root: Path, index: int) -> int:
    service = SimulationService.from_config(data_root=root)
    history = HistoryService(service.history, service.cache)
    grid = GlobalGrid(2)
    requests = [
        GridRequest(
            "nrlmsis21", STAMP, 385 + index, grid, driver_mode="database", synchronize=False
        ),
        GridRequest("jb2008", STAMP, 385 + index, grid, driver_mode="automatic"),
    ]
    fields = service.run(requests)
    hits = service.run(requests)
    for field, hit in zip(fields, hits, strict=True):
        assert field.run_id and hit.run_id
        assert history.details(field.run_id)["status"] == "success"
        assert history.details(hit.run_id)["status"] == "cache_hit"
        assert result_hash(history.open_result(field.run_id)) == result_hash(hit)
    bundle = GridExportService(service.history).export(fields, root / "exports")
    for field in fields:
        assert field.run_id
        for artifact in history.details(field.run_id)["artifacts"]:
            assert file_sha256(Path(artifact["path"])) == artifact["sha256"]
    assert len(list(bundle.iterdir())) == 14

    def cancel(update: Progress) -> None:
        if update.stage == "computing" and update.completed > 0:
            task.cancel()

    task = service.create_task(
        [
            GridRequest(
                "nrlmsis21", STAMP, 785 + index, grid, driver_mode="database", synchronize=False
            )
        ],
        progress=cancel,
    )
    try:
        task.run()
    except SimulationCancelled:
        assert task.snapshot.stage == "cancelled" and task.snapshot.run_id
        assert history.details(task.snapshot.run_id)["status"] == "cancelled"
        assert task.task_id in (root / "logs" / "model.log").read_text(encoding="utf-8")
    else:
        raise AssertionError("Expected cooperative cancellation")
    return len(list(bundle.iterdir()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, nargs=2, required=True)
    parser.add_argument("--cycles", type=int, default=24)
    args = parser.parse_args()
    if args.cycles < 2:
        parser.error("Use at least two cycles")
    roots = [root.resolve() for root in args.root]
    assert roots[0] != roots[1]
    start = perf_counter()
    samples = {"before": resources()}
    initial: Counter[str] = Counter()
    for root in roots:
        service = SimulationService.from_config(data_root=root)
        initial.update(row["status"] for row in service.history.list_runs(limit=10000))
    exports = 0
    for index in range(args.cycles):
        exports += cycle(roots[index % 2], index)
        if index in {0, args.cycles // 2 - 1, args.cycles - 1}:
            samples[f"cycle_{index + 1}"] = resources()

    # Inject diagnostic text into the disposable workspace to exercise production rotation.
    logger = logging.getLogger("thermodensity.stability_acceptance")
    for _ in range(86):
        logger.info("ROTATION TEST %s", "x" * 65536)
    rotations = list(roots[(args.cycles - 1) % 2].glob("logs/app.log.*"))
    assert rotations and all(entry.stat().st_size <= 5 * 1024 * 1024 for entry in rotations)
    total: Counter[str] = Counter()
    for root in roots:
        service = SimulationService.from_config(data_root=root)
        total.update(row["status"] for row in service.history.list_runs(limit=10000))
        assert (
            ObservationRepository(service.history.database_path)
            .download_jobs(status="running")
            .empty
        )
        assert not list(root.glob("exports/grid-*/summary.json.pending"))
        assert not list(root.glob("cache/model_results/.thermodensity-grid-*.tmp"))
    total.subtract(initial)
    expected = Counter(success=2 * args.cycles, cache_hit=2 * args.cycles, cancelled=args.cycles)
    assert total == expected, f"Unexpected run counts: {total} (expected {expected})"
    print(
        json.dumps(
            {
                "cycles": args.cycles,
                "duration_seconds": perf_counter() - start,
                "runs": +total,
                "exports": exports,
                "resources": samples,
                "app_log_rotations": len(rotations),
                "running_downloads": 0,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
