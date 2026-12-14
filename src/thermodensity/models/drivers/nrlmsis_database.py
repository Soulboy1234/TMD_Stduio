"""Assemble NRLMSIS drivers from GFZ observed flux and official Ap/ap products."""

from dataclasses import replace
from datetime import datetime
from statistics import mean
from typing import cast

from thermodensity.core.exceptions import DriverError
from thermodensity.core.schemas import (
    DriverInterpolation,
    ProvenanceStatus,
    SimulationRequest,
    SourceRecord,
)
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.models.base import ModelMetadata, ResolvedDrivers
from thermodensity.models.drivers.database import DatabaseDriverReader
from thermodensity.models.drivers.interpolation import (
    BIN,
    DAY,
    bin_fraction,
    blend,
    day_fraction,
)
from thermodensity.models.drivers.timed import resolve_timed
from thermodensity.models.nrlmsis21 import (
    ap_bins,
    daily,
    flux_day,
    flux_window,
    midnight,
    use_storm_history,
)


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
        linear = request.driver_interpolation == DriverInterpolation.LINEAR
        solar = {time: flux_window(time) for time in times}
        next_solar = {time: flux_window(midnight(time) + DAY) for time in times} if linear else {}
        flux_days = {flux_day(time)[0] for time in times}
        if linear:
            flux_days |= {day + DAY for day in flux_days}
        flux = self.reader.read(
            products["Fobs"],
            "F10.7",
            (tag for days in (*solar.values(), *next_solar.values()) for tag in days),
            "sfu",
            synchronize=request.synchronize,
        )
        if bad := min(
            (tag for tag, value in flux.values.items() if not 0 < value <= 400),
            default=None,
        ):
            raise DriverError(f"GFZ Fobs outside the NRLMSIS sanity range at {bad.isoformat()}")
        ap_days = {daily(time)[0] for time in times}
        if linear:
            ap_days |= {day + DAY for day in ap_days}
        daily_ap = self.reader.read(
            products["Ap"],
            "Ap",
            ap_days,
            "index",
            synchronize=request.synchronize,
        )
        data: dict[str, dict[datetime, float | tuple[float, ...]]] = {
            "F10.7": {
                time: blend(
                    flux.values[flux_day(time)[0]],
                    flux.values[flux_day(time)[0] + DAY],
                    day_fraction(time),
                )
                if linear
                else flux.values[flux_day(time)[0]]
                for time in times
            },
            "F10.7_81d": {
                time: blend(
                    mean(flux.values[tag] for tag in solar[time]),
                    mean(flux.values[tag] for tag in next_solar[time]),
                    day_fraction(time),
                )
                if linear
                else mean(flux.values[tag] for tag in solar[time])
                for time in times
            },
            "Ap": {
                time: blend(
                    daily_ap.values[daily(time)[0]],
                    daily_ap.values[daily(time)[0] + DAY],
                    day_fraction(time),
                )
                if linear
                else daily_ap.values[daily(time)[0]]
                for time in times
            },
        }
        average_days = {tag for days in (*solar.values(), *next_solar.values()) for tag in days}
        sources: dict[str, tuple[SourceRecord, ...]] = {
            "F10.7": sources_for(flux.sources, flux_days),
            "F10.7_81d": sources_for(flux.sources, average_days),
            "Ap": sources_for(daily_ap.sources, ap_days),
        }
        if use_storm_history(request):
            bins = {time: ap_bins(time) for time in times}
            ap_tags = {tag for days in bins.values() for tag in days}
            if linear:
                ap_tags |= {tag + BIN for tag in ap_tags}
            ap = self.reader.read(
                products["ap"],
                "ap",
                ap_tags,
                "index",
                synchronize=request.synchronize,
            )
            data["ap_history"] = {
                time: history_columns(
                    [
                        blend(ap.values[tag], ap.values[tag + BIN], bin_fraction(time))
                        for tag in bins[time]
                    ]
                )
                if linear
                else history_columns([ap.values[tag] for tag in bins[time]])
                for time in times
            }
            sources["ap_history"] = sources_for(ap.sources, ap_tags)

        methods = {
            "F10.7_81d": "arithmetic mean of 81 contiguous daily GFZ Fobs samples",
            "ap_history": "four 3 h bins then arithmetic means of 12–33 h and 36–57 h",
        }
        if linear:
            methods["F10.7"] = "previous-day GFZ Fobs"
            methods["Ap"] = "daily GFZ Ap"
            methods["ap_history"] = "blend each 3 h bin before the 12–33 h and 36–57 h means"
            methods = {
                name: f"linear time interpolation between the two bracketing samples; {text}"
                for name, text in methods.items()
            }
            # Preserve upstream flags, including any gap filling, independently of
            # the time interpolation applied here to the selected model inputs.
            sources = {
                name: tuple(replace(s, interpolation_status="time_linear") for s in records)
                for name, records in sources.items()
            }

        return resolve_timed(
            request,
            metadata,
            "duckdb-gfz",
            data,
            sources,
            methods,
            ProvenanceStatus.COMPLETE,
        )
