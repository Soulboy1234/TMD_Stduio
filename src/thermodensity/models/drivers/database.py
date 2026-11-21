"""Read exact observation bins through the Phase 1 query and synchronization services."""

from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast

import httpx
import pandas as pd

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import DriverError
from thermodensity.core.operation import checkpoint, report_operation
from thermodensity.core.schemas import SourceRecord
from thermodensity.data.coverage import merge_windows
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService, SyncMode, SyncPolicy
from thermodensity.data.types import Product, TimeWindow
from thermodensity.services.data_service import DataService


@dataclass(frozen=True)
class IndexedValues:
    values: dict[datetime, float]
    sources: tuple[SourceRecord, ...]


def sync_policy(settings: AppSettings) -> SyncPolicy:
    return SyncPolicy(
        max_attempts=settings.sync_max_attempts,
        retry_backoff=settings.sync_retry_backoff_seconds,
        min_request_interval=settings.sync_min_request_interval_seconds,
        max_response_bytes=settings.sync_max_response_bytes,
        refresh_recent=timedelta(days=settings.sync_refresh_recent_days),
        refresh_after=timedelta(hours=settings.sync_refresh_after_hours),
    )


@contextmanager
def gfz_sync(
    settings: AppSettings, repository: ObservationRepository
) -> Iterator[DataSynchronizationService]:
    with httpx.Client(timeout=settings.sync_timeout_seconds, follow_redirects=True) as client:
        yield DataSynchronizationService(
            repository, settings.data_root, client, (GfzProvider(),), policy=sync_policy(settings)
        )


class DatabaseDriverReader:
    def __init__(
        self,
        data: DataService,
        synchronize: Callable[[], AbstractContextManager[DataSynchronizationService]] | None,
    ) -> None:
        self.data = data
        self.synchronize = synchronize

    def read(
        self,
        product: Product,
        parameter: str,
        times: Iterable[datetime],
        unit: str,
        *,
        synchronize: bool,
    ) -> IndexedValues:
        checkpoint()
        report_operation(f"检查驱动 · {product.source}/{product.product_id} · {parameter}")
        expected = set(times)
        windows = merge_windows(TimeWindow(time, time + product.step) for time in expected)
        failures: list[str] = []
        if synchronize and self.synchronize is not None:
            with self.synchronize() as sync:
                for window in windows:
                    report = sync.synchronize(
                        product, window, parameters=(parameter,), mode=SyncMode.ONLINE
                    )
                    failures.extend(job.error for job in report.jobs if job.error)
        values: dict[datetime, float] = {}
        grouped: dict[tuple[str, str, str | None, str, str], list[tuple[datetime, int]]]
        grouped = defaultdict(list)
        for window in windows:
            checkpoint()
            frame = self.data.query_dataframe(
                window,
                source=product.source,
                product_id=product.product_id,
                parameters=(parameter,),
                cadence_seconds=product.cadence_seconds,
            )
            for row in cast("Iterable[Any]", frame.itertuples(index=False)):
                time = pd.Timestamp(row.time_utc).to_pydatetime()
                if time not in expected or pd.isna(row.value) or row.unit != unit:
                    continue
                values[time] = float(row.value)
                key = (
                    str(row.source_url),
                    str(row.raw_path),
                    str(row.version_code) if pd.notna(row.version_code) else None,
                    str(row.sha256),
                    f"{row.quality_flag},{row.processing_level}",
                )
                grouped[key].append((time, int(row.revision_id)))
        if missing := sorted(expected - values.keys()):
            gaps = merge_windows(TimeWindow(time, time + product.step) for time in missing)
            hints = ", ".join(f"[{gap.start.isoformat()}, {gap.end.isoformat()})" for gap in gaps)
            detail = f" ({failures[0]})" if failures else ""
            raise DriverError(
                f"Database {product.source}/{product.product_id}: missing {len(missing)} "
                f"{parameter} sample(s) UTC {hints}{detail}"
            )
        sources = tuple(
            SourceRecord(
                product.source,
                product.product_id,
                url,
                path,
                release,
                digest,
                tuple(flags.split(",")),
                "filled" if flags.startswith("interpolated,") else "none",
                "not_predicted" if product.source == "gfz" and "definitive" in flags else "unknown",
                tuple(time for time, _ in rows),
                tuple(revision for _, revision in rows),
            )
            for (url, path, release, digest, flags), rows in grouped.items()
        )
        return IndexedValues(values, sources)
