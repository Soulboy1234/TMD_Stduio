"""TMD histories from Studio's exact OMNI minute and daily products."""

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import cast

import httpx
import numpy as np

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import DriverError
from thermodensity.core.operation import checkpoint
from thermodensity.core.result import encode_json
from thermodensity.core.schemas import (
    DriverInterpolation,
    ProvenanceStatus,
    SimulationRequest,
    SourceRecord,
)
from thermodensity.data.coverage import merge_windows
from thermodensity.data.providers.base import sync_timeout
from thermodensity.data.providers.omni import OmniProvider
from thermodensity.data.providers.omni_daily import DAILY_PRODUCT
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService, sync_policy
from thermodensity.data.types import TimeWindow
from thermodensity.models.base import ModelMetadata, ResolvedDrivers
from thermodensity.models.drivers.database import DatabaseDriverReader
from thermodensity.models.drivers.interpolation import DAY, blend, blend_each
from thermodensity.models.drivers.nrlmsis_database import sources_for
from thermodensity.models.drivers.timed import resolve_timed
from thermodensity.models.drivers.tmd_current import window_fill_sources, with_window_neighbors
from thermodensity.models.tmd_resnet.features import (
    MINUTE,
    history_means,
    history_windows,
    minute_window_tags,
    solar_tags,
)
from thermodensity.models.tmd_resnet.screening import SCREENED_NAMES, screen_history

PARAMETERS = {
    "symh": "SYM-H",
    "ae": "AE",
    "bx": "bx_gsm",
    "by": "by_gsm",
    "bz": "bz_gsm",
    "sw_n": "proton_density",
    "sw_v": "sw_speed",
    "sw_t": "proton_temperature",
}


class _LinearSampling:
    """Map distinct request times to native nodes, without padding exact endpoints."""

    def __init__(self, times: tuple[datetime, ...], cadence: timedelta) -> None:
        self.brackets = {}
        nodes: set[datetime] = set()
        for t in times:
            left = solar_tags(t)[0] if cadence == DAY else t.replace(second=0, microsecond=0)
            right = left if t == left else left + cadence
            nodes.update((left, right))
            self.brackets[t] = (left, right, (t - left) / cadence)
        self.nodes = tuple(sorted(nodes))
        self.evidence = {
            "method": "linear in physical units after native aggregation",
            "cadence_seconds": int(cadence.total_seconds()),
            "brackets": [
                {"time_utc": t, "left_utc": left, "right_utc": right, "right_weight": weight}
                for t, (left, right, weight) in self.brackets.items()
            ],
        }

    def scalar(self, values: Mapping[datetime, float]) -> dict[datetime, float]:
        return {
            t: blend(values[left], values[right], weight)
            for t, (left, right, weight) in self.brackets.items()
        }

    def histories(
        self, values: Mapping[datetime, tuple[float, ...]]
    ) -> dict[datetime, tuple[float, ...]]:
        return {
            t: blend_each(values[left], values[right], weight)
            for t, (left, right, weight) in self.brackets.items()
        }


@contextmanager
def omni_sync(
    settings: AppSettings, repository: ObservationRepository
) -> Iterator[DataSynchronizationService]:
    with httpx.Client(timeout=sync_timeout(settings), follow_redirects=True) as client:
        yield DataSynchronizationService(
            repository, settings.data_root, client, (OmniProvider(),), policy=sync_policy(settings)
        )


def required_minutes(times: tuple[datetime, ...], *, delayed: bool) -> set[datetime]:
    """Merge before expanding; repeated spatial UTCs never multiply window work."""
    windows = merge_windows(
        TimeWindow(a, b) for t in times for a, b in history_windows(t, delayed=delayed)
    )
    return {tag for w in windows for tag in minute_window_tags(w.start, w.end)}


class TmdResNetDatabaseProvider:
    def __init__(self, reader: DatabaseDriverReader) -> None:
        self.reader = reader

    def resolve(self, request: SimulationRequest, metadata: ModelMetadata) -> ResolvedDrivers:
        if request.synchronize:
            with self.reader.session() as reader:
                drivers = self._resolve(request, metadata, reader)
                if not reader.has_updates:
                    return drivers
                # OMNI refreshes entire rows. Filling a later parameter (or a
                # neighbor used for interpolation) can revise earlier inputs.
                # Rebuild both values and evidence from the final locked state.
                del drivers
                return self._resolve(request, metadata, reader.snapshot())
        return self._resolve(request, metadata, self.reader)

    def _resolve(
        self, request: SimulationRequest, metadata: ModelMetadata, reader: DatabaseDriverReader
    ) -> ResolvedDrivers:
        times = tuple(sorted(set(cast(list[datetime], request.time_utc.ravel().tolist()))))
        # An orbit can freeze the two daily inputs and the minute histories
        # on separate UTC grids. Read only the requested group, once per source.
        requirements = {r.name: r for r in metadata.required_drivers}
        data: dict[str, dict[datetime, float | tuple[float, ...]]] = {}
        sources: dict[str, tuple[SourceRecord, ...]] = {}
        methods: dict[str, str] = {}
        if "f107" in requirements:
            solar = (
                _LinearSampling(times, DAY)
                if request.driver_interpolation == DriverInterpolation.LINEAR
                else None
            )
            days = {t: solar_tags(t)[0] for t in (solar.nodes if solar else times)}
            average_days = {
                day: tuple(day + n * DAY for n in range(-40, 41)) for day in set(days.values())
            }
            flux_tags = {d for tags in average_days.values() for d in tags}
            flux = reader.read(
                DAILY_PRODUCT, "F10.7", flux_tags, "sfu", synchronize=request.synchronize
            )
            for stamp, value in flux.values.items():
                if not np.isfinite(value) or not 0 < value <= 1000 or value == 999.9:
                    raise DriverError(f"TMD OMNI daily F10.7 invalid at {stamp.isoformat()}")
            means = {
                day: float(np.mean([flux.values[d] for d in tags]))
                for day, tags in average_days.items()
            }
            for key, series in (("f107", flux.values), ("f107a", means)):
                data[key] = (
                    dict(solar.scalar(series)) if solar else {t: series[d] for t, d in days.items()}
                )
            sources = {
                "f107": sources_for(flux.sources, set(days.values())),
                "f107a": sources_for(flux.sources, flux_tags),
            }
            methods = {
                "f107": (
                    "OMNI omni2_daily F10.7 adjusted to 1 AU; "
                    "target UTC calendar day; no substitution"
                ),
                "f107a": (
                    "arithmetic mean of 81 complete daily OMNI 1 AU adjusted F10.7 samples; "
                    "target day ±40 days; no fill or trailing fallback"
                ),
            }
            if solar:
                for key in ("f107", "f107a"):
                    methods[key] = encode_json(
                        {"method": methods[key], "time_sampling": solar.evidence}
                    )
        # Resolve each history at each distinct *native* minute first. All
        # seven components share the same weights, including delayed inputs.
        minute = (
            _LinearSampling(times, MINUTE)
            if request.driver_interpolation != DriverInterpolation.STEP
            else None
        )
        nodes = minute.nodes if minute else times
        product = next(p for p in OmniProvider().products if p.product_id == "OMNI_HRO_1MIN")
        delays = {name not in {"symh", "ae"} for name in PARAMETERS if name in requirements}
        minute_tags = {delayed: required_minutes(nodes, delayed=delayed) for delayed in delays}
        screened_any = False
        for name, parameter in PARAMETERS.items():
            if name not in requirements:
                continue
            checkpoint()
            delayed = name not in {"symh", "ae"}
            requirement = requirements[name]
            indexed = reader.read(
                product,
                parameter,
                minute_tags[delayed],
                requirement.unit,
                synchronize=request.synchronize,
                **(
                    {"retain_invalid": True, "allow_missing": True}
                    if name in SCREENED_NAMES
                    else {}
                ),
            )
            if name in SCREENED_NAMES:
                linear = request.model_options.get("current_gap", "linear") == "linear"
                bounds = (requirement.minimum, requirement.maximum)
                if linear:
                    indexed = with_window_neighbors(
                        reader,
                        indexed,
                        product,
                        parameter,
                        requirement.unit,
                        nodes,
                        name,
                        bounds,
                        synchronize=request.synchronize,
                    )
                try:
                    history = screen_history(
                        indexed.values,
                        nodes,
                        name,
                        (requirement.minimum, requirement.maximum),
                        indexed.sources,
                        current_linear=linear,
                    )
                except ValueError as error:
                    raise DriverError(f"TMD {parameter}: {error}") from error
                data[name] = dict(minute.histories(history.values) if minute else history.values)
                sources[name] = window_fill_sources(history, indexed.sources)
                stats = history.statistics
                if minute:
                    stats["time_sampling"] = minute.evidence
                stats["excluded_source_records"] = [
                    asdict(source) for source in sources_for(indexed.sources, set(history.excluded))
                ]
                stats["interpolation_endpoint_sources"] = [
                    asdict(source)
                    for source in sources_for(
                        indexed.sources,
                        {
                            p[key]
                            for key_name in ("current_interpolations", "history_interpolations")
                            for p in stats[key_name]
                            for key in ("left_utc", "right_utc")
                        },
                    )
                ]
                if name == "bx":
                    stats["coordinate_conversion"] = "BX_GSE is GSM Bx via GSE/GSM shared X axis"
                methods[name] = encode_json(stats)
                screened_any |= bool(history.excluded)
                continue
            for stamp, value in indexed.values.items():
                low = 0 if name == "ae" else requirement.minimum
                if not np.isfinite(value) or not low <= value <= requirement.maximum:
                    raise DriverError(f"TMD OMNI {parameter} invalid at {stamp.isoformat()}")
            try:
                means_by_time = history_means(indexed.values, nodes, delayed=delayed)
                data[name] = dict(minute.histories(means_by_time) if minute else means_by_time)
            except ValueError as error:
                raise DriverError(f"TMD {parameter}: {error}") from error
            sources[name] = indexed.sources
            delay = 8 if delayed else 0
            missing_policy = "no gap fill" if minute else "no interpolation"
            methods[name] = (
                f"OMNI_HRO_1MIN {parameter}; delay={delay} min; current=(end-1min,end]; "
                "history UTC=[end-3h,end),[end-6h,end-3h),[end-9h,end-6h),"
                "[end-12h,end-9h),[end-33h,end-12h),[end-57h,end-33h); "
                f"sample_counts=[1,180,180,180,180,1260,1440]; missing=0; {missing_policy}; "
                "integer UTC minute selection, no floating-day epsilon"
            )
            if minute:
                methods[name] = encode_json(
                    {
                        "method": methods[name],
                        "time_sampling": minute.evidence,
                    }
                )
        return resolve_timed(
            request,
            metadata,
            "duckdb-omni-tmd-resnet",
            data,
            sources,
            methods,
            ProvenanceStatus.PARTIAL if screened_any else ProvenanceStatus.COMPLETE,
        )
