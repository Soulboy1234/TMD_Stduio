"""Use published SET rows and derive the correction used by the JB2008 kernel."""

from collections import defaultdict
from dataclasses import replace
from datetime import datetime, timedelta
from typing import cast

from thermodensity.core.exceptions import DriverError
from thermodensity.core.interpolation import interpolate_integer
from thermodensity.core.schemas import ProvenanceStatus, SimulationRequest
from thermodensity.data.providers.jb2008_drivers import JB2008DriverProvider
from thermodensity.data.types import Product, TimeWindow
from thermodensity.models.base import ModelMetadata, ResolvedDrivers
from thermodensity.models.drivers.database import DatabaseDriverReader, IndexedValues
from thermodensity.models.drivers.timed import resolve_timed
from thermodensity.models.jb2008 import JB_REQUIREMENTS

HOUR = timedelta(hours=1)
SOLAR_PRODUCT, DTC_PRODUCT = JB2008DriverProvider().products


def dtc_hours(time: datetime) -> tuple[datetime, ...]:
    hour = time.replace(minute=0, second=0, microsecond=0)
    return (hour,) if hour == time else (hour, hour + HOUR)


def wanted_samples(request: SimulationRequest) -> dict[str, set[datetime]]:
    times = set(cast(list[datetime], request.time_utc.ravel().tolist()))
    return {
        r.name: {
            tag
            for time in times
            for tag in (dtc_hours(time) if r.name == "dTc" else r.time_tags(time))
        }
        for r in JB_REQUIREMENTS
    }


def driver_windows(request: SimulationRequest) -> dict[Product, TimeWindow]:
    samples = wanted_samples(request)
    result = {}
    for product in (SOLAR_PRODUCT, DTC_PRODUCT):
        times = {tag for name in product.parameters for tag in samples[name]}
        result[product] = TimeWindow(min(times), max(times) + product.step)
    return result


def assemble(
    request: SimulationRequest,
    metadata: ModelMetadata,
    provider_id: str,
    data: dict[str, IndexedValues],
    status: ProvenanceStatus,
) -> ResolvedDrivers:
    times = set(cast(list[datetime], request.time_utc.ravel().tolist()))
    output: dict[str, dict[datetime, float]] = defaultdict(dict)
    source_details = {}
    for requirement in JB_REQUIREMENTS:
        index = data[requirement.name]
        source_details[requirement.name] = index.sources
        for time in times:
            if requirement.name != "dTc":
                output[requirement.name][time] = index.values[requirement.time_tags(time)[0]]
                continue
            hours = dtc_hours(time)
            if any(
                not 0 <= index.values[hour] <= 2000 or not float(index.values[hour]).is_integer()
                for hour in hours
            ):
                raise DriverError(f"Invalid SET dTc in source hour(s) for {time.isoformat()}")
            value = index.values[hours[0]]
            if len(hours) == 2:
                value = interpolate_integer(
                    int(value), int(index.values[hours[1]]), time - hours[0], HOUR
                )
            output["dTc"][time] = value
    if any(len(dtc_hours(time)) > 1 for time in times):
        source_details["dTc"] = tuple(
            replace(source, interpolation_status="model_linear") for source in source_details["dTc"]
        )
    return resolve_timed(
        request,
        metadata,
        provider_id,
        output,
        source_details,
        {
            "dTc": "SET DTCFILE; contiguous hourly linear sampling, then nearest integer K",
            **{
                r.name: "SET SOLFSMY; published center average at the index's model lag"
                for r in JB_REQUIREMENTS
                if r.name.endswith("_81d")
            },
        },
        status,
    )


class Jb2008DatabaseProvider:
    def __init__(self, reader: DatabaseDriverReader) -> None:
        self.reader = reader

    def resolve(self, request: SimulationRequest, metadata: ModelMetadata) -> ResolvedDrivers:
        times = wanted_samples(request)
        return assemble(
            request,
            metadata,
            "duckdb-set",
            {
                r.name: self.reader.read(
                    DTC_PRODUCT if r.name == "dTc" else SOLAR_PRODUCT,
                    r.name,
                    times[r.name],
                    r.unit,
                    synchronize=False,
                )
                for r in JB_REQUIREMENTS
            },
            ProvenanceStatus.COMPLETE,
        )
