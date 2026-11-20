"""Inspect and synchronize the Phase 1 data center from the command line."""

import argparse
import sys
from collections.abc import Sequence
from datetime import timedelta

import httpx

from thermodensity.app.bootstrap import initialize_application
from thermodensity.core.exceptions import ThermoDensityError
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.data.providers.kyoto_hapi import KyotoHapiProvider
from thermodensity.data.providers.omni import OmniProvider
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService, SyncMode, SyncPolicy
from thermodensity.data.types import TimeWindow, parse_utc


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="thermodensity-data", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("catalog", help="List available range-based products")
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
        window = TimeWindow(args.start, args.end)
        settings = initialize_application()
        repository = ObservationRepository(settings.database_path)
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
                service.product(args.source, args.product),
                window,
                parameters=args.parameter,
                mode=SyncMode(args.mode),
            )
    except (ThermoDensityError, ValueError, OverflowError) as error:
        print(f"thermodensity-data: {error}", file=sys.stderr)
        return 2

    for job in result.jobs:
        message = job.error if job.error is not None else f"{job.rows} observations"
        print(
            f"{job.job_id} [{job.window.start}, {job.window.end}): "
            f"{message} ({job.attempts} attempts)"
        )
    for state, by_parameter in (("missing", result.after.missing), ("stale", result.after.stale)):
        for parameter, windows in by_parameter.items():
            for gap in windows:
                print(f"{state} {parameter} [{gap.start}, {gap.end})")
    print("Coverage complete" if result.after.complete else "Coverage incomplete")
    return int(not result.after.complete or any(job.error for job in result.jobs))
