"""Assemble NRLMSIS drivers from GFZ observed flux and official Ap/ap products."""

from dataclasses import replace
from datetime import datetime
from statistics import mean
from typing import cast

from thermodensity.core.exceptions import DriverError
from thermodensity.core.schemas import ProvenanceStatus, SimulationRequest, SourceRecord
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.models.base import ModelMetadata, ResolvedDrivers
from thermodensity.models.drivers.database import DatabaseDriverReader
from thermodensity.models.drivers.timed import resolve_timed
from thermodensity.models.nrlmsis21 import ap_bins, daily, flux_day, flux_window, use_storm_history


def history_columns(values: list[float]) -> tuple[float, ...]:
    return (*values[:4], mean(values[4:12]), mean(values[12:20]))


def sources_for(
    sources: tuple[SourceRecord, ...], required: set[datetime]
) -> tuple[SourceRecord, ...]:
    selected = []
    for source in sources:
        pairs = [
            (time, revision)
            for time, revision in zip(
                source.source_time_tags, source.observation_revision_ids, strict=True
            )
            if time in required
        ]
        if pairs:
            selected.append(
                replace(
                    source,
                    source_time_tags=tuple(time for time, _ in pairs),
                    observation_revision_ids=tuple(revision for _, revision in pairs),
                )
            )
    return tuple(selected)


class NrlmsisDatabaseProvider:
    def __init__(self, reader: DatabaseDriverReader) -> None:
        self.reader = reader

    def resolve(self, request: SimulationRequest, metadata: ModelMetadata) -> ResolvedDrivers:
        products = {product.product_id: product for product in GfzProvider().products}
        times = set(cast(list[datetime], request.time_utc.ravel().tolist()))
        solar = {time: flux_window(time) for time in times}
        flux = self.reader.read(
            products["Fobs"],
            "F10.7",
            (tag for days in solar.values() for tag in days),
            "sfu",
            synchronize=request.synchronize,
        )
        if bad := min(
            (tag for tag, value in flux.values.items() if not 0 < value <= 400),
            default=None,
        ):
            raise DriverError(f"GFZ Fobs outside the NRLMSIS sanity range at {bad.isoformat()}")
        daily_ap = self.reader.read(
            products["Ap"],
            "Ap",
            (daily(time)[0] for time in times),
            "index",
            synchronize=request.synchronize,
        )
        data: dict[str, dict[datetime, float | tuple[float, ...]]] = {
            "F10.7": {time: flux.values[flux_day(time)[0]] for time in times},
            "F10.7_81d": {time: mean(flux.values[tag] for tag in solar[time]) for time in times},
            "Ap": {time: daily_ap.values[daily(time)[0]] for time in times},
        }
        flux_days = {flux_day(time)[0] for time in times}
        average_days = {tag for days in solar.values() for tag in days}
        ap_days = {daily(time)[0] for time in times}
        sources: dict[str, tuple[SourceRecord, ...]] = {
            "F10.7": sources_for(flux.sources, flux_days),
            "F10.7_81d": sources_for(flux.sources, average_days),
            "Ap": sources_for(daily_ap.sources, ap_days),
        }
        if use_storm_history(request):
            bins = {time: ap_bins(time) for time in times}
            ap = self.reader.read(
                products["ap"],
                "ap",
                (tag for days in bins.values() for tag in days),
                "index",
                synchronize=request.synchronize,
            )
            data["ap_history"] = {
                time: history_columns([ap.values[tag] for tag in bins[time]]) for time in times
            }
            sources["ap_history"] = sources_for(
                ap.sources, {tag for days in bins.values() for tag in days}
            )

        return resolve_timed(
            request,
            metadata,
            "duckdb-gfz",
            data,
            sources,
            {
                "F10.7_81d": "arithmetic mean of 81 contiguous daily GFZ Fobs samples",
                "ap_history": "four 3 h bins then arithmetic means of 12–33 h and 36–57 h",
            },
            ProvenanceStatus.COMPLETE,
        )
