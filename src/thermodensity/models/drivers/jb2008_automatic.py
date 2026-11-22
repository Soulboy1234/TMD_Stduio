"""Acquire SET snapshots atomically and reuse checked cache without touching DuckDB."""

import json
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep

import httpx

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import DataFormatError, DownloadError, DriverError
from thermodensity.core.operation import checkpoint, report_operation, wait_before_retry
from thermodensity.core.schemas import ProvenanceStatus, SimulationRequest, SourceRecord
from thermodensity.core.workspace_lock import workspace_lock
from thermodensity.data.ingestion.archive import store_raw
from thermodensity.data.providers.base import Payload, download_http
from thermodensity.data.providers.jb2008_drivers import JB2008DriverProvider
from thermodensity.data.types import Product, Quality, TimeWindow
from thermodensity.models.base import ModelMetadata, ResolvedDrivers
from thermodensity.models.drivers.database import IndexedValues
from thermodensity.models.drivers.jb2008 import assemble, wanted_samples


@dataclass(frozen=True)
class Snapshot:
    path: str
    sha256: str
    url: str


class Jb2008AutomaticProvider:
    def __init__(
        self,
        settings: AppSettings,
        source: JB2008DriverProvider | None = None,
        client_factory: Callable[[], httpx.Client] | None = None,
    ) -> None:
        self.settings = settings
        self.source = source or JB2008DriverProvider()
        self._client = client_factory or (
            lambda: httpx.Client(timeout=settings.sync_timeout_seconds, follow_redirects=True)
        )
        self.manifest = settings.data_root / "cache" / "jb2008" / "snapshots.json"

    def resolve(self, request: SimulationRequest, metadata: ModelMetadata) -> ResolvedDrivers:
        wanted = wanted_samples(request)
        try:
            with workspace_lock(self.settings.data_root, waiting=checkpoint):
                checkpoint()
                cached = self._from_cache(wanted)
                if cached is None:
                    report_operation("Automatic · 请求 SET 官方驱动快照")
                    cached = self._refresh(wanted)
                else:
                    report_operation("Automatic · 使用通过校验的本地 SET 快照")
            return assemble(request, metadata, "set-https", cached, ProvenanceStatus.PARTIAL)
        except (DataFormatError, DownloadError, OSError, TypeError, KeyError, ValueError) as error:
            raise DriverError(f"JB2008 automatic drivers unavailable: {error}") from error

    def _from_cache(
        self,
        wanted: dict[str, set[datetime]],
    ) -> dict[str, IndexedValues] | None:
        if not self.manifest.is_file():
            return None
        retrieved = datetime.fromtimestamp(self.manifest.stat().st_mtime, UTC)
        expiry = timedelta(hours=self.settings.sync_refresh_after_hours)
        newest = max(tag for tags in wanted.values() for tag in tags)
        recent = timedelta(days=self.settings.sync_refresh_recent_days)
        if datetime.now(UTC) - retrieved >= expiry and newest >= retrieved - recent:
            return None
        try:
            items = json.loads(self.manifest.read_text())
            return self._read(tuple(Snapshot(**value) for value in items), wanted)
        except (OSError, ValueError, KeyError, TypeError, DataFormatError):
            return None

    def _refresh(self, wanted: dict[str, set[datetime]]) -> dict[str, IndexedValues]:
        snapshots = []
        with self._client() as client:
            for product in self.source.products:
                checkpoint()
                window = self._window(product, wanted)
                (payload,) = self.source.download(
                    product,
                    window,
                    lambda url, params, role: self._fetch(client, url, params, role),
                )
                raw = store_raw(
                    self.settings.data_root,
                    product,
                    payload.role,
                    payload.url,
                    payload.body,
                    payload.headers,
                    datetime.now(UTC),
                )
                snapshots.append(Snapshot(raw.relative_path, raw.sha256, raw.source_url))
                if product != self.source.products[-1]:
                    wait_before_retry(self.settings.sync_min_request_interval_seconds, sleep)
        checkpoint()
        resolved = self._read(tuple(snapshots), wanted)
        checkpoint()
        self.manifest.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", dir=self.manifest.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                json.dump([snapshot.__dict__ for snapshot in snapshots], stream)
                stream.close()
                temporary.replace(self.manifest)
            finally:
                temporary.unlink(missing_ok=True)
        return resolved

    def _fetch(
        self, client: httpx.Client, url: str, params: Mapping[str, str], role: str
    ) -> Payload:
        for attempt in range(self.settings.sync_max_attempts):
            checkpoint()
            try:
                return download_http(
                    client, url, params, role, self.settings.sync_max_response_bytes
                )
            except DownloadError as error:
                if not error.retryable or attempt + 1 == self.settings.sync_max_attempts:
                    raise
                wait_before_retry(
                    error.retry_delay(self.settings.sync_retry_backoff_seconds * 2**attempt), sleep
                )
        raise AssertionError("At least one SET download attempt is configured")

    @staticmethod
    def _window(product: Product, wanted: dict[str, set[datetime]]) -> TimeWindow:
        times = {time for name in product.parameters for time in wanted[name]}
        return TimeWindow(min(times), max(times) + product.step)

    def _read(
        self,
        snapshots: tuple[Snapshot, ...],
        wanted: dict[str, set[datetime]],
    ) -> dict[str, IndexedValues]:
        resolved = {}
        for product, snapshot in zip(self.source.products, snapshots, strict=True):
            expected = Path("raw") / product.source / product.product_id / f"{snapshot.sha256}.raw"
            if Path(snapshot.path) != expected:
                raise DataFormatError(f"Invalid SET cache manifest path for {product.product_id}")
            body = (self.settings.data_root / expected).read_bytes()
            if sha256(body).hexdigest() != snapshot.sha256:
                raise DataFormatError(f"Invalid SET cache hash for {product.product_id}")
            rows = self.source.parse(
                product, self._window(product, wanted), (Payload("data", snapshot.url, body, {}),)
            )
            values: dict[str, dict[datetime, float]] = defaultdict(dict)
            evidence: dict[str, dict[tuple[str | None, str, str | None], list[datetime]]]
            evidence = defaultdict(lambda: defaultdict(list))
            for row in rows:
                name = row.parameter
                if row.time_utc not in wanted[name] or row.value is None:
                    continue
                if row.time_utc in values[name]:
                    raise DataFormatError(f"Duplicate SET {name} sample at {row.time_utc}")
                if name == "dTc" and not 0 <= row.value <= 2000:
                    raise DataFormatError(f"Invalid SET dTc at {row.time_utc}")
                values[name][row.time_utc] = row.value
                evidence[name][row.version_code, row.quality_flag, row.source_flag].append(
                    row.time_utc
                )
            for name in product.parameters:
                if missing := wanted[name] - values[name].keys():
                    raise DriverError(
                        f"Missing SET {name} samples in {product.product_id} "
                        f"from {min(missing)} through {max(missing)}"
                    )
                sources = tuple(
                    SourceRecord(
                        "jb2008",
                        product.product_id,
                        snapshot.url,
                        snapshot.path,
                        version,
                        snapshot.sha256,
                        (quality, "unknown", *((f"Ssrc={code}",) if code is not None else ())),
                        "filled" if quality == Quality.INTERPOLATED else "unknown",
                        "unknown",
                        tuple(times),
                    )
                    for (version, quality, code), times in evidence[name].items()
                )
                resolved[name] = IndexedValues(values[name], sources)
        return resolved
