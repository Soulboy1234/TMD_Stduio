"""Inspect and synchronize the Phase 1 data center from the command line."""

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import httpx

from thermodensity import __version__
from thermodensity.app.bootstrap import initialize_application
from thermodensity.core.config import load_settings
from thermodensity.core.exceptions import ThermoDensityError
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.data.providers.kyoto_hapi import KyotoHapiProvider
from thermodensity.data.providers.omni import OmniProvider
from thermodensity.data.repositories.observations import DownloadStatus, ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService, SyncMode, SyncPolicy
from thermodensity.data.types import TimeWindow, parse_utc
from thermodensity.services.backup_service import (
    create_backup,
    external_status,
    restore_backup,
    verify_backup,
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="thermodensity-data", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("catalog", help="List available range-based products")
    jobs = commands.add_parser("jobs", help="Show persisted download history")
    jobs.add_argument("--status", choices=list(DownloadStatus))
    retry = commands.add_parser("retry", help="Retry a failed, cancelled or interrupted job")
    retry.add_argument("job_id", type=UUID)
    backup = commands.add_parser("backup", help="Create a verified snapshot of the selected root")
    backup.add_argument("destination", type=Path)
    backup.add_argument("--previous-root", type=Path, help="Recorded root of a legacy local copy")
    verify = commands.add_parser("verify-backup", help="Verify a snapshot without restoring it")
    verify.add_argument("snapshot", type=Path)
    verify.add_argument(
        "--check-external", action="store_true", help="Read referenced external files"
    )
    restore = commands.add_parser("restore", help="Restore a verified snapshot to a new data root")
    restore.add_argument("snapshot", type=Path)
    restore.add_argument("destination", type=Path)
    sync = commands.add_parser("sync", help="Check or update a bounded UTC window")
    sync.add_argument("source")
    sync.add_argument("product")
    sync.add_argument("start", type=parse_utc, help="First UTC instant, inclusive")
    sync.add_argument("end", type=parse_utc, help="Last UTC boundary, exclusive")
    sync.add_argument("--parameter", action="append", help="Check only this parameter (repeatable)")
    sync.add_argument("--mode", choices=[mode.value for mode in SyncMode], default="offline")
    args = parser.parse_args(argv)

    providers = (OmniProvider(), GfzProvider(), KyotoHapiProvider())
    if args.command == "catalog":
        for provider in providers:
            for product in provider.products:
                print(
                    product.source,
                    product.product_id,
                    f"{product.cadence_seconds}s",
                    ", ".join(product.parameters),
                    sep="\t",
                )
        return 0

    try:
        if args.command in {"backup", "verify-backup", "restore"}:
            return _snapshot_command(args)
        settings = initialize_application()
        repository = ObservationRepository(settings.database_path)
        if args.command == "jobs":
            print(
                repository.download_jobs(status=args.status).to_json(
                    orient="records", date_format="iso", default_handler=str
                )
            )
            return 0
        if args.command == "retry":
            rows = repository.download_jobs(job_id=args.job_id)
            if rows.empty or not DownloadStatus(rows.iloc[0].status).retryable:
                raise ValueError(f"No retryable download job {args.job_id}")
            row = rows.iloc[0]
            source, product = row.source, row.product_id
            window = TimeWindow(row.requested_start_utc, row.requested_end_utc)
            parameters, mode = None, SyncMode.MANUAL
        else:
            source, product = args.source, args.product
            window = TimeWindow(args.start, args.end)
            parameters, mode = args.parameter, SyncMode(args.mode)
        policy = SyncPolicy(
            max_attempts=settings.sync_max_attempts,
            retry_backoff=settings.sync_retry_backoff_seconds,
            min_request_interval=settings.sync_min_request_interval_seconds,
            max_response_bytes=settings.sync_max_response_bytes,
            refresh_recent=timedelta(days=settings.sync_refresh_recent_days),
            refresh_after=timedelta(hours=settings.sync_refresh_after_hours),
        )
        with httpx.Client(timeout=settings.sync_timeout_seconds, follow_redirects=True) as client:
            service = DataSynchronizationService(
                repository, settings.data_root, client, providers, policy=policy
            )
            result = service.synchronize(
                service.product(source, product),
                window,
                parameters=parameters,
                mode=mode,
            )
    except KeyboardInterrupt:
        print("Operation interrupted by user", file=sys.stderr)
        return 130
    except (ThermoDensityError, ValueError, OverflowError) as error:
        print(f"thermodensity-data: {error}", file=sys.stderr)
        return 2

    for job in result.jobs:
        message = job.error if job.error is not None else f"{job.rows} observations"
        print(
            f"{job.job_id} [{job.window.start}, {job.window.end}): "
            f"{job.status}: {message} ({job.attempts} attempts)"
        )
    for state, by_parameter in (("missing", result.after.missing), ("stale", result.after.stale)):
        for parameter, windows in by_parameter.items():
            for gap in windows:
                print(f"{state} {parameter} [{gap.start}, {gap.end})")
    print("Coverage complete" if result.after.complete else "Coverage incomplete")
    return int(not result.after.complete or any(job.error for job in result.jobs))


def _snapshot_command(args: argparse.Namespace) -> int:
    if args.command == "backup":
        manifest = create_backup(
            load_settings().data_root, args.destination, previous_root=args.previous_root
        )
    elif args.command == "restore":
        manifest = restore_backup(args.snapshot, args.destination)
    else:
        manifest = verify_backup(args.snapshot)
        if args.check_external:
            references = [
                {**item.model_dump(), "status": external_status(item)}
                for item in manifest.external_files
            ]
            print(json.dumps(references, indent=2))
            return int(any(reference["status"] != "verified" for reference in references))
    print(manifest.model_dump_json(indent=2))
    return 0
