"""Plan range-based downloads, archive source responses and recheck coverage."""

import logging
import time
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from threading import Lock
from uuid import UUID

import httpx

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import DownloadError, SimulationCancelled, ThermoDensityError
from thermodensity.core.operation import checkpoint, report_operation, wait_before_retry
from thermodensity.core.workspace_lock import database_root, workspace_lock
from thermodensity.data.coverage import CoverageReport, CoverageState, merge_windows
from thermodensity.data.ingestion.archive import RawFile, store_raw
from thermodensity.data.providers.base import Payload, Provider, download_http
from thermodensity.data.repositories.coverage import CoverageRepository
from thermodensity.data.repositories.observations import DownloadStatus, ObservationRepository
from thermodensity.data.types import Product, TimeWindow, as_utc

logger = logging.getLogger(__name__)


class SyncMode(StrEnum):
    OFFLINE = "offline"
    ONLINE = "online"
    MANUAL = "manual"


@dataclass(frozen=True)
class SyncPolicy:
    max_attempts: int = 3
    retry_backoff: float = 1
    min_request_interval: float = 0.3
    max_response_bytes: int = 16 * 1024 * 1024
    refresh_recent: timedelta = timedelta(days=30)
    refresh_after: timedelta = timedelta(hours=24)

    def __post_init__(self) -> None:
        if (
            not 1 <= self.max_attempts <= 10
            or not 0 <= self.retry_backoff <= 60
            or not 0 <= self.min_request_interval <= 60
            or self.max_response_bytes <= 0
            or self.refresh_recent < timedelta()
            or self.refresh_after <= timedelta()
        ):
            raise ValueError("Invalid synchronization policy")


def sync_policy(settings: AppSettings) -> SyncPolicy:
    return SyncPolicy(
        max_attempts=settings.sync_max_attempts,
        retry_backoff=settings.sync_retry_backoff_seconds,
        min_request_interval=settings.sync_min_request_interval_seconds,
        max_response_bytes=settings.sync_max_response_bytes,
        refresh_recent=timedelta(days=settings.sync_refresh_recent_days),
        refresh_after=timedelta(hours=settings.sync_refresh_after_hours),
    )


@dataclass(frozen=True)
class JobResult:
    job_id: UUID
    window: TimeWindow
    attempts: int
    rows: int = 0
    error: str | None = None
    endpoint_unavailable: bool = False

    @property
    def status(self) -> DownloadStatus:
        return DownloadStatus.SUCCESS if self.error is None else DownloadStatus.FAILED


@dataclass(frozen=True)
class SyncResult:
    before: CoverageReport
    after: CoverageReport
    jobs: tuple[JobResult, ...]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _split(window: TimeWindow, limit: timedelta) -> Iterator[TimeWindow]:
    start = window.start
    while start < window.end:
        end = min(start + limit, window.end)
        yield TimeWindow(start, end)
        start = end


class DataSynchronizationService:
    """Coordinate a configured set of providers that support range requests."""

    def __init__(
        self,
        repository: ObservationRepository,
        data_root: Path,
        client: httpx.Client,
        providers: Sequence[Provider],
        *,
        policy: SyncPolicy = SyncPolicy(),
        now: Callable[[], datetime] = _utc_now,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.repository = repository
        self.coverage = CoverageRepository(repository.database_path)
        self.root = data_root
        self.client = client
        self.policy = policy
        self._now = now
        self._sleep = sleep
        self._next_request = 0.0
        self._rate_lock = Lock()
        self._products: dict[tuple[str, str], tuple[Product, Provider]] = {}
        for provider in providers:
            for product in provider.products:
                key = (product.source, product.product_id)
                if key in self._products:
                    raise ValueError(f"Duplicate data product {key}")
                self._products[key] = product, provider

    @property
    def products(self) -> tuple[Product, ...]:
        return tuple(product for product, _ in self._products.values())

    def product(self, source: str, product_id: str) -> Product:
        try:
            return self._products[(source, product_id)][0]
        except KeyError as error:
            raise ValueError(f"Unregistered data product {source}/{product_id}") from error

    def _timestamp(self) -> datetime:
        return as_utc(self._now())

    def check_coverage(
        self, product: Product, window: TimeWindow, parameters: Sequence[str] | None = None
    ) -> CoverageReport:
        selected = product.parameters if parameters is None else tuple(dict.fromkeys(parameters))
        if not selected or not set(selected).issubset(product.parameters):
            raise ValueError(f"Invalid parameters for {product.product_id}: {selected}")
        return self.coverage.check(
            product,
            window,
            selected,
            now=self._timestamp(),
            refresh_recent=self.policy.refresh_recent,
            refresh_after=self.policy.refresh_after,
        )

    def synchronize(
        self,
        product: Product,
        window: TimeWindow,
        *,
        parameters: Sequence[str] | None = None,
        mode: SyncMode = SyncMode.OFFLINE,
    ) -> SyncResult:
        with workspace_lock(database_root(self.repository.database_path), waiting=checkpoint):
            mode = SyncMode(mode)
            checkpoint()
            report_operation(f"检查覆盖 · {product.source}/{product.product_id}")
            before = self.check_coverage(product, window, parameters)
            checkpoint()
            if mode == SyncMode.OFFLINE:
                return SyncResult(before, before, ())
            registered = self.product(product.source, product.product_id)
            if product != registered:
                raise ValueError(f"Product definition mismatch for {product.product_id}")
            _, provider = self._products[(product.source, product.product_id)]
            windows: tuple[TimeWindow, ...]
            if mode == SyncMode.MANUAL:
                aligned = window.aligned(product.cadence_seconds)
                windows = () if aligned is None else (aligned,)
            else:
                windows = merge_windows(
                    span.window for span in before.spans if span.state != CoverageState.AVAILABLE
                )
            planned = tuple(
                chunk for span in windows for chunk in _split(span, product.max_request)
            )
            jobs_list = []
            for index, chunk in enumerate(planned, start=1):
                checkpoint()
                report_operation(f"同步 {index}/{len(planned)} · {chunk.start} → {chunk.end}")
                job = self._run_job(provider, product, chunk)
                jobs_list.append(job)
                if job.endpoint_unavailable:
                    report_operation("数据源连接重试耗尽，停止本轮剩余缺口请求；已入库数据保留")
                    break
            checkpoint()
            if jobs_list:
                report_operation(f"复查已存覆盖 · {product.product_id}")
            jobs = tuple(jobs_list)
            after = self.check_coverage(product, window, parameters) if jobs else before
            return SyncResult(before, after, jobs)

    def manual_update(self, source: str, product_id: str, window: TimeWindow) -> SyncResult:
        return self.synchronize(self.product(source, product_id), window, mode=SyncMode.MANUAL)

    def _rate_limit(self) -> None:
        with self._rate_lock:
            delay = self._next_request - time.monotonic()
            if delay > 0:
                wait_before_retry(delay, self._sleep)
            self._next_request = time.monotonic() + self.policy.min_request_interval

    def _run_job(self, provider: Provider, product: Product, window: TimeWindow) -> JobResult:
        job_id = self.repository.start_job(product, window, self._timestamp())
        log = logging.LoggerAdapter(logger, {"task_id": str(job_id)})
        log.info(
            "Requesting %s/%s from %s to %s",
            product.source,
            product.product_id,
            window.start,
            window.end,
        )
        previous_files: list[RawFile] = []
        for attempt in range(1, self.policy.max_attempts + 1):
            files: list[RawFile] = []

            def fetch(
                url: str, params: Mapping[str, str], role: str, archive: list[RawFile] = files
            ) -> Payload:
                checkpoint()
                self._rate_limit()
                checkpoint()
                payload = download_http(
                    self.client, url, params, role, self.policy.max_response_bytes
                )
                archive.append(
                    store_raw(
                        self.root,
                        product,
                        role,
                        payload.url,
                        payload.body,
                        payload.headers,
                        self._timestamp(),
                    )
                )
                return payload

            try:
                checkpoint()
                report_operation(f"请求 {product.product_id} · 第 {attempt} 次 · {job_id}")
                payloads = provider.download(product, window, fetch)
                checkpoint()
                rows = provider.parse(product, window, payloads)
                checkpoint()
                report_operation(f"写入已校验观测 · {len(rows):,} 条")
                checkpoint()
                self.repository.complete_job(
                    job_id,
                    product,
                    window,
                    rows,
                    (*previous_files, *files),
                    self._timestamp(),
                    attempt,
                )
            except (SimulationCancelled, KeyboardInterrupt) as error:
                self.repository.cancel_job(
                    job_id,
                    self._timestamp(),
                    attempt,
                    str(error) or "操作已取消",
                    (*previous_files, *files),
                )
                log.info("Download cancelled on attempt %d", attempt)
                raise
            except ThermoDensityError as error:
                try:
                    checkpoint()
                except (SimulationCancelled, KeyboardInterrupt) as cancelled:
                    self.repository.cancel_job(
                        job_id,
                        self._timestamp(),
                        attempt,
                        str(cancelled) or "操作已取消",
                        (*previous_files, *files),
                    )
                    raise
                if (
                    isinstance(error, DownloadError)
                    and error.retryable
                    and attempt < self.policy.max_attempts
                ):
                    log.warning("Attempt %d failed: %s", attempt, error)
                    report_operation(f"下载失败，等待退避重试 · {error}")
                    previous_files.extend(
                        replace(raw, role=f"attempt-{attempt}/{raw.role}") for raw in files
                    )
                    try:
                        wait_before_retry(
                            error.retry_delay(self.policy.retry_backoff * 2 ** (attempt - 1)),
                            self._sleep,
                        )
                    except (SimulationCancelled, KeyboardInterrupt) as cancelled:
                        self.repository.cancel_job(
                            job_id,
                            self._timestamp(),
                            attempt,
                            str(cancelled) or "操作已取消",
                            previous_files,
                        )
                        raise
                    continue
                self.repository.fail_job(
                    job_id, self._timestamp(), attempt, str(error), (*previous_files, *files)
                )
                log.error("Download failed on attempt %d: %s", attempt, error)
                return JobResult(
                    job_id,
                    window,
                    attempt,
                    error=str(error),
                    endpoint_unavailable=isinstance(error, DownloadError)
                    and error.endpoint_unavailable,
                )
            log.info(
                "Download succeeded on attempt %d. Observations by quality: %s",
                attempt,
                dict(Counter(row.quality_flag.value for row in rows)),
            )
            return JobResult(job_id, window, attempt, len(rows))
        raise AssertionError("Synchronization policy must allow at least one attempt")
