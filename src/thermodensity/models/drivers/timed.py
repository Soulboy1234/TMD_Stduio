"""Align UTC-indexed driver samples to the request's broadcast geometry."""

from collections.abc import Mapping
from datetime import datetime
from typing import cast

import numpy as np

from thermodensity.core.schemas import (
    DriverProvenance,
    FloatArray,
    ProvenanceStatus,
    SimulationRequest,
    SourceRecord,
)
from thermodensity.models.base import ModelMetadata, ResolvedDrivers


def resolve_timed(
    request: SimulationRequest,
    metadata: ModelMetadata,
    provider_id: str,
    samples: Mapping[str, Mapping[datetime, float | tuple[float, ...]]],
    sources: Mapping[str, tuple[SourceRecord, ...]],
    methods: Mapping[str, str],
    status: ProvenanceStatus,
) -> ResolvedDrivers:
    times = cast(list[datetime], request.time_utc.ravel().tolist())
    values: dict[str, FloatArray] = {}
    traces = []
    for driver in (*metadata.required_drivers, *metadata.optional_drivers):
        if driver.name not in samples:
            continue
        series = samples[driver.name]
        shape = request.shape + ((driver.width,) if driver.width > 1 else ())
        values[driver.name] = np.asarray([series[time] for time in times], dtype=float).reshape(
            shape
        )
        traces.append(
            DriverProvenance(
                driver.name,
                driver.unit,
                driver.expected_tags(request),
                sources[driver.name],
                methods.get(driver.name),
            )
        )
    return ResolvedDrivers(values, request.driver_mode, provider_id, tuple(traces), status)
