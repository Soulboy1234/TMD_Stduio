"""Data center operations for the desktop's selected workspace."""

import math
from bisect import bisect_left
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import httpx
import pandas as pd

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import SimulationCancelled, ThermoDensityError
from thermodensity.core.files import atomic_output
from thermodensity.core.operation import checkpoint, report_operation
from thermodensity.core.schemas import SimulationRequest
from thermodensity.data.providers.base import Provider
from thermodensity.data.providers.catalog import supported_providers
from thermodensity.data.repositories.coverage import CoverageRepository
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import (
    DataSynchronizationService,
    SyncMode,
    SyncResult,
    sync_policy,
)
from thermodensity.data.types import Product, TimeWindow
from thermodensity.models.drivers.jb2008 import driver_windows
from thermodensity.services.data_service import DataService, QueryFilters
from thermodensity.services.history_service import HistoryService


@dataclass(frozen=True)
class Overview:
    size_bytes: int
    stored: pd.DataFrame
    coverage: pd.DataFrame
    downloads: pd.DataFrame
    runs: list[dict[str, Any]]


@dataclass(frozen=True)
class Series:
    """One plotted line, kept tied to the parameter it was queried for."""

    parameter: str
    unit: str
    label: str
    times: tuple[Any, ...]
    values: tuple[float, ...]
    cadence_seconds: int = 0


@dataclass(frozen=True)
class BrowseResult:
    records: pd.DataFrame
    series: tuple[Series, ...]
    plotted: int


def nearest_observation(series: Series, moment: Any) -> tuple[Any, float] | None:
    """Closest real sample to ``moment``; gap markers and distant samples are skipped."""
    times = series.times
    values = series.values
    if not times:
        return None
    index = bisect_left(times, moment)
    best: tuple[float, Any, float] | None = None
    for offset in range(12):
        for position in (index - 1 - offset, index + offset):
            if not 0 <= position < len(times):
                continue
            value = values[position]
            if not math.isfinite(value):
                continue
            distance = abs((times[position] - moment).total_seconds())
            if best is None or distance < best[0]:
                best = (distance, times[position], value)
    if best is None:
        return None
    if best[0] > max(series.cadence_seconds, 60) * 1.5:
        return None
    return best[1], best[2]


@dataclass(frozen=True)
class PeriodCoverage:
    """Parameters actually stored for one product inside one UTC year."""

    label: str
    start_utc: str
    end_utc: str
    parameters: tuple[str, ...]
    rows: int


@dataclass(frozen=True)
class ProductCoverage:
    source: str
    product_id: str
    cadence_seconds: int
    parameters: tuple[str, ...]
    rows: int
    first_utc: str | None
    last_utc: str | None
    updated_utc: str | None
    periods: tuple[PeriodCoverage, ...]


@dataclass(frozen=True)
class SourceCoverage:
    source: str
    enabled: bool
    rows: int
    first_utc: str | None
    last_utc: str | None
    parameters: tuple[str, ...]
    products: tuple[ProductCoverage, ...]
    # Exclusive boundary for a download window. last_utc is a sample timestamp.
    end_utc: str | None


@dataclass(frozen=True)
class SyncOverview:
    generated_at: str
    sources: tuple[SourceCoverage, ...]


@dataclass(frozen=True)
class CalendarDay:
    """One UTC day of the coverage calendar, colored by its stored density."""

    date: str
    samples: int
    expected: int
    products: int
    level: int


@dataclass(frozen=True)
class CalendarProduct:
    source: str
    product_id: str
    cadence_seconds: int
    parameters: tuple[str, ...]
    samples: int
    days: int


@dataclass(frozen=True)
class CoverageCalendar:
    generated_at: str
    source: str | None
    first_day: str | None
    last_day: str | None
    expected_per_day: int
    days: tuple[CalendarDay, ...]
    products: tuple[CalendarProduct, ...]

    @property
    def total_samples(self) -> int:
        return sum(day.samples for day in self.days)


def _density_level(samples: int, expected: int) -> int:
    """Map a day's stored timestamps to one of five shades, 0 meaning no data."""
    if samples <= 0 or expected <= 0:
        return 0
    ratio = min(1.0, samples / expected)
    return 1 + min(3, int(ratio * 4))


@dataclass(frozen=True)
class SyncOutcome:
    """One product's share of a multi-product synchronization request."""

    product: Product
    result: SyncResult | None = None
    error: str | None = None
    skipped: str | None = None


class DesktopDataService:
    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.repository = ObservationRepository(settings.database_path)
        self.data = DataService(self.repository)
        self.providers: tuple[Provider, ...] = supported_providers()

    @property
    def products(self) -> tuple[Product, ...]:
        return tuple(product for provider in self.providers for product in provider.products)

    def overview(self, history: HistoryService) -> Overview:
        return Overview(
            self.settings.database_path.stat().st_size,
            self.repository.stored_ranges(),
            CoverageRepository(self.settings.database_path).latest_checks(),
            self.jobs(),
            history.list_runs(limit=30),
        )

    def sync_overview(self, disabled_sources: set[str]) -> SyncOverview:
        """Report stored time coverage and per-year parameters for every product."""
        stored = {
            (row.source, row.product_id, int(row.cadence_seconds)): row
            for row in cast(
                "Iterable[Any]", self.repository.stored_ranges().itertuples(index=False)
            )
        }
        yearly: dict[tuple[str, str, int], dict[str, dict[str, Any]]] = {}
        for row in cast(
            "Iterable[Any]", self.repository.yearly_parameters().itertuples(index=False)
        ):
            key = (row.source, row.product_id, int(row.cadence_seconds))
            label = str(pd.Timestamp(row.period_start).year)
            entry = yearly.setdefault(key, {}).setdefault(
                label, {"parameters": set(), "rows": 0, "first": None, "last": None}
            )
            entry["rows"] += int(row.rows)
            if int(row.nonnull_rows) > 0:
                entry["parameters"].add(row.parameter)
            entry["first"] = _earliest(entry["first"], row.first_utc)
            entry["last"] = _latest(entry["last"], row.last_utc)

        grouped: dict[str, list[ProductCoverage]] = {}
        for product in self.products:
            key = (product.source, product.product_id, product.cadence_seconds)
            stock = stored.get(key)
            periods = tuple(
                PeriodCoverage(
                    label,
                    _iso(values["first"]) or "",
                    _iso(values["last"]) or "",
                    tuple(sorted(values["parameters"])),
                    int(values["rows"]),
                )
                for label, values in sorted(yearly.get(key, {}).items())
            )
            grouped.setdefault(product.source, []).append(
                ProductCoverage(
                    product.source,
                    product.product_id,
                    product.cadence_seconds,
                    product.parameters,
                    int(stock.rows) if stock is not None else 0,
                    _iso(stock.first_utc) if stock is not None else None,
                    _iso(stock.last_utc) if stock is not None else None,
                    _iso(stock.updated_utc) if stock is not None else None,
                    periods,
                )
            )

        sources = []
        for source in sorted(grouped):
            items = grouped[source]
            firsts = [item.first_utc for item in items if item.first_utc]
            lasts = [item.last_utc for item in items if item.last_utc]
            # A late three-hour sample and an earlier daily sample have
            # different right edges. Unpopulated products contribute neither.
            end = max(
                (
                    pd.Timestamp(item.last_utc) + pd.Timedelta(seconds=item.cadence_seconds)
                    for item in items
                    if item.rows and item.last_utc
                ),
                default=None,
            )
            sources.append(
                SourceCoverage(
                    source,
                    source not in disabled_sources,
                    sum(item.rows for item in items),
                    min(firsts) if firsts else None,
                    max(lasts) if lasts else None,
                    tuple(sorted({name for item in items for name in item.parameters})),
                    tuple(items),
                    _iso(end),
                )
            )
        return SyncOverview(_iso(datetime.now(UTC)) or "", tuple(sources))

    def coverage_calendar(self, source: str | None = None) -> CoverageCalendar:
        """Aggregate stored timestamps per UTC day for the contribution-style grid.

        Density compares stored timestamps with what the products that actually
        have local records would store in a complete day at their native cadence.
        Products without a single stored row stay out of the denominator so the
        grid still shows density for a partially downloaded source; the payload
        keeps them in ``products`` so the page can report the missing ones.
        """
        scoped = tuple(item for item in self.products if source is None or item.source == source)
        daily = self.repository.daily_coverage()
        per_day: dict[str, dict[str, int]] = {}
        per_product: dict[tuple[str, str], dict[str, int]] = {}
        for row in cast("Iterable[Any]", daily.itertuples(index=False)):
            if source is not None and row.source != source:
                continue
            day = pd.Timestamp(row.day_utc).date().isoformat()
            samples = int(row.samples)
            entry = per_day.setdefault(day, {"samples": 0, "products": 0})
            entry["samples"] += samples
            entry["products"] += 1
            stat = per_product.setdefault(
                (str(row.source), str(row.product_id)), {"samples": 0, "days": 0}
            )
            stat["samples"] += samples
            stat["days"] += 1

        expected_per_day = sum(
            max(1, 86_400 // item.cadence_seconds)
            for item in scoped
            if per_product.get((item.source, item.product_id), {}).get("samples", 0) > 0
        )
        days = tuple(
            CalendarDay(
                day,
                values["samples"],
                expected_per_day,
                values["products"],
                _density_level(values["samples"], expected_per_day),
            )
            for day, values in sorted(per_day.items())
        )
        summaries = tuple(
            CalendarProduct(
                item.source,
                item.product_id,
                item.cadence_seconds,
                item.parameters,
                per_product.get((item.source, item.product_id), {}).get("samples", 0),
                per_product.get((item.source, item.product_id), {}).get("days", 0),
            )
            for item in scoped
        )
        return CoverageCalendar(
            _iso(datetime.now(UTC)) or "",
            source,
            days[0].date if days else None,
            days[-1].date if days else None,
            expected_per_day,
            days,
            summaries,
        )

    def jobs(self) -> pd.DataFrame:
        return self.repository.download_jobs()

    @staticmethod
    def set_windows(moment: datetime) -> dict[Product, TimeWindow]:
        # The SET driver time rules depend only on the UTC moment.
        return driver_windows(
            SimulationRequest(model="jb2008", time=moment, altitude_km=0, latitude=0, longitude=0)
        )

    def sync(
        self, product: Product, window: TimeWindow, mode: SyncMode, disabled_sources: set[str]
    ) -> SyncResult:
        if mode != SyncMode.OFFLINE and product.source in disabled_sources:
            raise ValueError(f"数据源 {product.source} 已停用，请启用后再发送请求")
        with httpx.Client(
            timeout=self.settings.sync_timeout_seconds, follow_redirects=True
        ) as client:
            service = DataSynchronizationService(
                self.repository,
                self.settings.data_root,
                client,
                self.providers,
                policy=sync_policy(self.settings),
            )
            return service.synchronize(product, window, mode=mode)

    def sync_products(
        self,
        products: Sequence[Product],
        window: TimeWindow,
        mode: SyncMode,
        disabled_sources: set[str],
    ) -> tuple[SyncOutcome, ...]:
        """Synchronize several products in one job, isolating per-product failures."""
        targets = tuple(products)
        if not targets:
            raise ValueError("没有可同步的数据产品")
        runnable = [item for item in targets if item.source not in disabled_sources]
        if mode != SyncMode.OFFLINE and not runnable:
            raise ValueError("所选数据源均已停用，请先启用后再发送请求")
        outcomes: list[SyncOutcome] = []
        with httpx.Client(
            timeout=self.settings.sync_timeout_seconds, follow_redirects=True
        ) as client:
            service = DataSynchronizationService(
                self.repository,
                self.settings.data_root,
                client,
                self.providers,
                policy=sync_policy(self.settings),
            )
            for index, product in enumerate(targets, start=1):
                if mode != SyncMode.OFFLINE and product.source in disabled_sources:
                    outcomes.append(SyncOutcome(product, skipped="数据源已停用"))
                    continue
                checkpoint()
                report_operation(
                    f"同步 {index}/{len(targets)} · {product.source}/{product.product_id}"
                )
                try:
                    result = service.synchronize(product, window, mode=mode)
                except SimulationCancelled:
                    raise
                except (ThermoDensityError, ValueError, OSError) as error:
                    outcomes.append(SyncOutcome(product, error=str(error) or type(error).__name__))
                    continue
                outcomes.append(SyncOutcome(product, result=result))
        return tuple(outcomes)

    def browse(self, window: TimeWindow, filters: QueryFilters) -> BrowseResult:
        frame = self.data.query_dataframe(window, **filters)
        requested = [str(item) for item in filters.get("parameters") or ()]
        rank = {name: index for index, name in enumerate(requested)}
        series: list[Series] = []
        groups = ["parameter", "source", "product_id", "cadence_seconds", "unit"]
        # Every row of the requested window is plotted: a global head() would cut
        # the chart short of the end date and starve later parameters.
        for (parameter, source, product, cadence, unit), part in frame.groupby(groups, sort=False):
            times = []
            values = []
            previous = None
            step = pd.Timedelta(seconds=int(str(cadence)))
            for row in cast("Iterable[Any]", part.itertuples(index=False)):
                stamp = pd.Timestamp(row.time_utc)
                if previous is not None and stamp - previous > step:
                    times.append(previous + step)
                    values.append(float("nan"))
                times.append(stamp)
                values.append(float(row.value) if pd.notna(row.value) else float("nan"))
                previous = stamp
            series.append(
                Series(
                    parameter=str(parameter),
                    unit=str(unit),
                    label=f"{source}/{product} · {cadence} s",
                    times=tuple(times),
                    values=tuple(values),
                    cadence_seconds=int(str(cadence)),
                )
            )
        # Keep the caller's parameter order so chart rows follow the selection.
        series.sort(key=lambda item: (rank.get(item.parameter, len(rank)), item.parameter))
        return BrowseResult(frame, tuple(series), len(frame))

    @staticmethod
    def export_csv(path: Path, data: BrowseResult) -> Path:
        try:
            with atomic_output(path, replace=False) as temporary:
                data.records.to_csv(temporary, index=False)
        except FileExistsError as error:
            raise FileExistsError(f"CSV 文件已存在，请选择其他文件名：{path}") from error
        return path


def _iso(value: Any) -> str | None:
    """Format a database timestamp as an explicit UTC instant."""
    if value is None:
        return None
    stamp = pd.Timestamp(value)
    if pd.isna(stamp):
        return None
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    return stamp.tz_convert("UTC").isoformat().replace("+00:00", "Z")


def _earliest(current: Any, value: Any) -> Any:
    candidate = pd.Timestamp(value)
    if current is None or pd.isna(current):
        return None if pd.isna(candidate) else candidate
    return current if pd.Timestamp(current) <= candidate else candidate


def _latest(current: Any, value: Any) -> Any:
    candidate = pd.Timestamp(value)
    if current is None or pd.isna(current):
        return None if pd.isna(candidate) else candidate
    return current if pd.Timestamp(current) >= candidate else candidate
