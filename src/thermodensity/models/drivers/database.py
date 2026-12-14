"""Read exact observation bins through the Phase 1 query and synchronization services."""

from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast

import httpx
import pandas as pd

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import DriverError
from thermodensity.core.operation import checkpoint, report_operation
from thermodensity.core.schemas import SourceRecord
from thermodensity.core.workspace_lock import database_root, workspace_lock
from thermodensity.data.coverage import CoverageState, merge_windows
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
        self.has_updates = False
        self._mode = SyncMode.ONLINE
        self._session_errors: dict[tuple[Product, str, datetime], str] | None = None

    def snapshot(self) -> "DatabaseDriverReader":
        """Recheck final coverage inside the session, without any further downloads."""
        frozen = DatabaseDriverReader(self.data, self.synchronize)
        frozen._mode = SyncMode.OFFLINE
        frozen._session_errors = self._session_errors
        return frozen

    @contextmanager
    def session(self) -> Iterator["DatabaseDriverReader"]:
        """Share the client/provider route for one model's complete driver snapshot."""
        root = database_root(self.data.repository.database_path)
        with workspace_lock(root, waiting=checkpoint):
            if self.synchronize is None:
                yield self
            else:
                with self.synchronize() as sync:
                    reader = DatabaseDriverReader(self.data, lambda: nullcontext(sync))
                    reader._session_errors = {}
                    yield reader

    def read(
        self,
        product: Product,
        parameter: str,
        times: Iterable[datetime],
        unit: str,
        *,
        synchronize: bool,
        retain_invalid: bool = False,
        allow_missing: bool = False,
    ) -> IndexedValues:
        checkpoint()
        report_operation(f"检查驱动 · {product.source}/{product.product_id} · {parameter}")
        expected = set(times)
        windows = merge_windows(TimeWindow(time, time + product.step) for time in expected)
        present: set[datetime] = set()
        checked = synchronize and self.synchronize is not None
        if retain_invalid and checked:
            # Archived bad values are observations to screen, not transport gaps.
            # A genuinely absent timestamp must still be downloaded or reported.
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
                    stamp = pd.Timestamp(row.time_utc).to_pydatetime()
                    if stamp in expected and row.unit == unit:
                        present.add(stamp)
        failures: list[str] = []
        refresh_issues: dict[datetime, tuple[str, str]] = {}
        if synchronize and self.synchronize is not None:
            with self.synchronize() as sync:
                sync_windows = windows
                if retain_invalid:
                    stale = [
                        span.window
                        for window in windows
                        for span in sync.check_coverage(product, window, (parameter,)).spans
                        if span.state == CoverageState.STALE
                    ]
                    sync_windows = merge_windows(
                        [
                            *(TimeWindow(t, t + product.step) for t in expected - present),
                            *stale,
                        ]
                    )
                for index, window in enumerate(sync_windows):
                    report = sync.synchronize(
                        product, window, parameters=(parameter,), mode=self._mode
                    )
                    if self._session_errors is not None:
                        self.has_updates |= any(job.rows for job in report.jobs)
                    failures.extend(job.error for job in report.jobs if job.error)
                    affected = tuple(
                        span.window
                        for span in report.after.spans
                        if span.state != CoverageState.AVAILABLE
                    )
                    if affected:
                        error = next(
                            (job.error for job in report.jobs if job.error),
                            "refresh completed but required samples remain stale or missing",
                        )
                        for stamp in expected:
                            for span in affected:
                                if span.start <= stamp < span.end:
                                    label = f"[{span.start.isoformat()}, {span.end.isoformat()})"
                                    refresh_issues[stamp] = (label, error)
                                    break
                    if any(job.endpoint_unavailable for job in report.jobs):
                        # No further network attempts. Still classify all unvisited
                        # spans so allowed stale data remain explicitly marked stale.
                        for pending in sync_windows[index + 1 :]:
                            remaining = sync.check_coverage(product, pending, (parameter,))
                            for pending_span in remaining.spans:
                                if pending_span.state == CoverageState.AVAILABLE:
                                    continue
                                for stamp in expected:
                                    if pending_span.window.contains(stamp):
                                        label = (
                                            f"[{pending_span.window.start.isoformat()}, "
                                            f"{pending_span.window.end.isoformat()})"
                                        )
                                        refresh_issues[stamp] = (label, failures[-1])
                        break
        if self._session_errors is not None:
            # Retain original errors only for samples still stale after all writes.
            for stamp, (label, error) in refresh_issues.items():
                issue_key = (product, parameter, stamp)
                if self._mode == SyncMode.ONLINE:
                    self._session_errors[issue_key] = error
                elif issue_key in self._session_errors:
                    refresh_issues[stamp] = (label, self._session_errors[issue_key])
        values: dict[datetime, float] = {}
        grouped: dict[
            tuple[str, str, str | None, str, str],
            list[tuple[datetime, int, datetime]],
        ]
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
                if time not in expected or row.unit != unit:
                    continue
                if pd.isna(row.value) and not retain_invalid:
                    continue
                values[time] = float("nan") if pd.isna(row.value) else float(row.value)
                key = (
                    str(row.source_url),
                    str(row.raw_path),
                    str(row.version_code) if pd.notna(row.version_code) else None,
                    str(row.sha256),
                    f"{row.quality_flag},{row.processing_level}",
                )
                grouped[key].append(
                    (
                        time,
                        int(row.revision_id),
                        pd.Timestamp(row.last_seen_at_utc).to_pydatetime(),
                    )
                )
        if (missing := sorted(expected - values.keys())) and not allow_missing:
            gaps = merge_windows(TimeWindow(time, time + product.step) for time in missing)
            hints = ", ".join(f"[{gap.start.isoformat()}, {gap.end.isoformat()})" for gap in gaps)
            detail = f" ({failures[0]})" if failures else ""
            raise DriverError(
                f"Database {product.source}/{product.product_id}: missing {len(missing)} "
                f"{parameter} sample(s) UTC {hints}{detail}"
            )
        refresh_status = "fresh" if checked else "not_checked"
        sources = []
        for (url, path, release, digest, flags), rows in grouped.items():
            issues = {refresh_issues[time] for time, _, _ in rows if time in refresh_issues}
            quality = tuple(flags.split(",")) + (("stale",) if issues else ())
            sources.append(
                SourceRecord(
                    product.source,
                    product.product_id,
                    url,
                    path,
                    release,
                    digest,
                    quality,
                    "filled" if flags.startswith("interpolated,") else "none",
                    "not_predicted"
                    if product.source == "gfz" and "definitive" in flags
                    else "unknown",
                    tuple(time for time, _, _ in rows),
                    tuple(revision for _, revision, _ in rows),
                    "stale_after_refresh" if issues else refresh_status,
                    "; ".join(sorted({error for _, error in issues})) or None,
                    tuple(sorted({window for window, _ in issues})),
                    max(seen for _, _, seen in rows),
                )
            )
        return IndexedValues(values, tuple(sources))
