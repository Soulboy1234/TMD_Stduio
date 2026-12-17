"""Plan range-based downloads, archive source responses and recheck coverage."""

import logging
import time
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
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
from thermodensity.data.providers.base import (
    ArchiveProvider,
    Fetch,
    Payload,
    Provider,
    download_http,
)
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
    archive_fallback: bool = True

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
        archive_fallback=settings.sync_archive_fallback,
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


def _split(window: TimeWindow, product: Product) -> Iterator[TimeWindow]:
    start = window.start
    while start < window.end:
        end = min(start + product.max_request, window.end)
        if product.monthly_archive and (end.year, end.month) != (start.year, start.month):
            # One job references exactly one raw data snapshot.
            end = end.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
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
        batch: bool = False,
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
        # Only a desktop batch shares failures across products. Independent calls
        # (even on a reused service) must be able to reconnect immediately.
        self._connection_failures: Counter[tuple[str, str, int | None]] | None = (
            Counter() if batch else None
        )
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
                    span.window
                    for span in before.spans
                    if span.state != CoverageState.AVAILABLE and not span.archived_fill
                )
            planned = tuple(chunk for span in windows for chunk in _split(span, product))
            jobs_list = []
            # Bound reuse to one file and one synchronize() call, including disjoint gaps.
            snapshots: dict[str, tuple[Payload, RawFile]] = {}
            for index, chunk in enumerate(planned, start=1):
                checkpoint()
                report_operation(f"同步 {index}/{len(planned)} · {chunk.start} → {chunk.end}")
                job = self._run_job(provider, product, chunk, snapshots)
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

    @contextmanager
    def _connection_attempt(self, url: str) -> Iterator[str]:
        """Account for actual connection failures, including a provider's fallback."""
        checkpoint()
        endpoint = httpx.URL(url)
        origin = (endpoint.scheme, endpoint.host, endpoint.port)
        failures = self._connection_failures
        # A single transient failure must not suppress a sibling product.
        if failures is not None and failures[origin] >= max(2, self.policy.max_attempts):
            raise DownloadError(
                f"{endpoint.host} 本轮连续 {failures[origin]} 次连接失败，暂停请求该站点。"
                "请检查网络或代理，恢复后补全缺失。",
                endpoint_unavailable=True,
            )
        self._rate_limit()
        checkpoint()
        try:
            yield endpoint.host
        except DownloadError as error:
            if failures is not None:
                if error.endpoint_unavailable:
                    failures[origin] += 1
                else:
                    failures.pop(origin, None)
            raise
        if failures is not None:
            failures.pop(origin, None)

    def _run_job(
        self,
        provider: Provider,
        product: Product,
        window: TimeWindow,
        snapshots: dict[str, tuple[Payload, RawFile]],
    ) -> JobResult:
        fallback = (
            provider.archive_request(product, window)
            if self.policy.archive_fallback and isinstance(provider, ArchiveProvider)
            else None
        )
        job_id = self.repository.start_job(product, window, self._timestamp())
        log = logging.LoggerAdapter(logger, {"task_id": str(job_id)})
        log.info(
            "Synchronizing %s/%s from %s to %s",
            product.source,
            product.product_id,
            window.start,
            window.end,
        )
        previous_files: list[RawFile] = []
        attempts_sent = 0
        archive_failure: str | None = None

        def download(fetch: Fetch) -> tuple[Payload, ...]:
            nonlocal archive_failure
            try:
                return provider.download(product, window, fetch)
            except DownloadError as error:
                if not fallback or not error.endpoint_unavailable:
                    raise
                if archive_failure is None:
                    message = f"连接失败，尝试同一产品的原档 · {fallback.url}"
                    log.warning("%s · %s", message, error)
                    report_operation(message)
                    try:
                        return (fetch(fallback.url, {}, "data"),)
                    except DownloadError as alternate:
                        if alternate.retryable:
                            raise
                        # A missing monthly file must not cancel retries of the live services.
                        archive_failure = str(alternate)
                raise DownloadError(
                    f"{error} · 备用原档不可用 · {archive_failure}",
                    retryable=error.retryable,
                    endpoint_unavailable=True,
                ) from error

        for attempt in range(1, self.policy.max_attempts + 1):
            files: list[RawFile] = []

            def fetch(
                url: str,
                params: Mapping[str, str],
                role: str,
                archive: list[RawFile] = files,
                number: int = attempt,
            ) -> Payload:
                nonlocal attempts_sent
                with self._connection_attempt(url) as host:
                    attempts_sent = number
                    report_operation(
                        f"请求 {product.product_id} · 第 {number} 次 · {host} · {job_id}"
                    )
                    limit = self.policy.max_response_bytes
                    if fallback and fallback.url == url and fallback.transfer:
                        payload = fallback.transfer(self.client.timeout, limit)
                    else:
                        payload = download_http(
                            self.client,
                            url,
                            params,
                            role,
                            limit,
                            fixed_url=fallback is not None and url == fallback.url,
                        )
                    if fallback and url == fallback.url and payload.url != url:
                        raise DownloadError(f"Unexpected archive redirect from {url}")
                raw = store_raw(
                    self.root,
                    product,
                    role,
                    payload.url,
                    payload.body,
                    payload.headers,
                    self._timestamp(),
                )
                archive.append(raw)
                return payload

            try:
                checkpoint()
                payloads: tuple[Payload, ...]
                if fallback and fallback.url in snapshots:
                    cached, raw = snapshots[fallback.url]
                    files.append(raw)
                    payloads = (cached,)
                    report_operation(f"复用本轮已校验原档 · {product.product_id}")
                else:
                    payloads = download(fetch)
                checkpoint()
                rows = provider.parse(product, window, payloads)
                if fallback and len(payloads) == 1 and payloads[0].url == fallback.url:
                    snapshots.clear()
                    snapshots[fallback.url] = payloads[0], files[-1]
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
                    attempts_sent,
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
                    job_id, self._timestamp(), attempts_sent, str(error), (*previous_files, *files)
                )
                log.error("Download failed after %d attempt(s): %s", attempts_sent, error)
                report_operation(f"{product.product_id} 下载失败 · {error}")
                return JobResult(
                    job_id,
                    window,
                    attempts_sent,
                    error=str(error),
                    endpoint_unavailable=isinstance(error, DownloadError)
                    and error.endpoint_unavailable,
                )
            log.info(
                "Sync succeeded after %d attempt(s). Observations by quality: %s",
                attempts_sent,
                dict(Counter(row.quality_flag.value for row in rows)),
            )
            return JobResult(job_id, window, attempts_sent, len(rows))
        raise AssertionError("Synchronization policy must allow at least one attempt")
