"""Data center operations for the desktop's selected workspace."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import httpx
import pandas as pd

from thermodensity.core.config import AppSettings
from thermodensity.core.files import atomic_output
from thermodensity.core.schemas import SimulationRequest
from thermodensity.data.providers.base import Provider
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.data.providers.jb2008_drivers import JB2008DriverProvider
from thermodensity.data.providers.kyoto_hapi import KyotoHapiProvider
from thermodensity.data.providers.omni import OmniProvider
from thermodensity.data.repositories.coverage import CoverageRepository
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService, SyncMode, SyncResult
from thermodensity.data.types import Product, TimeWindow
from thermodensity.models.drivers.database import sync_policy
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
    name: str
    unit: str
    times: tuple[Any, ...]
    values: tuple[float, ...]


@dataclass(frozen=True)
class BrowseResult:
    records: pd.DataFrame
    series: tuple[Series, ...]
    plotted: int


class DesktopDataService:
    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.repository = ObservationRepository(settings.database_path)
        self.data = DataService(self.repository)
        self.providers: tuple[Provider, ...] = (
            OmniProvider(),
            GfzProvider(),
            KyotoHapiProvider(),
            JB2008DriverProvider(),
        )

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

    def browse(self, window: TimeWindow, filters: QueryFilters) -> BrowseResult:
        frame = self.data.query_dataframe(window, **filters)
        limited = frame.head(100_000)
        series = []
        groups = ["parameter", "source", "product_id", "cadence_seconds", "unit"]
        for (parameter, source, product, cadence, unit), part in limited.groupby(
            groups, sort=False
        ):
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
                    f"{parameter} · {source}/{product} · {cadence} s",
                    str(unit),
                    tuple(times),
                    tuple(values),
                )
            )
        return BrowseResult(frame, tuple(series), len(limited))

    @staticmethod
    def export_csv(path: Path, data: BrowseResult) -> Path:
        with atomic_output(path) as temporary:
            data.records.to_csv(temporary, index=False)
        return path
