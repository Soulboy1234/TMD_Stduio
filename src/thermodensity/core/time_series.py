"""Fixed-location sampling on an explicit, inclusive UTC time axis."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from types import MappingProxyType
from typing import cast

import numpy as np

from thermodensity.core.schemas import (
    DriverInterpolation,
    DriverMode,
    QualityPolicy,
    SimulationRequest,
    utc_array,
)

MAX_TIME_SERIES_SAMPLES = 10_000


def inclusive_time_axis(
    start: datetime | str,
    end: datetime | str,
    step: timedelta,
    *,
    label: str = "时间序列",
) -> tuple[datetime, datetime, tuple[datetime, ...]]:
    """Parse an inclusive UTC axis; the end sample is always part of it."""
    start_time = cast(datetime, utc_array(start).item())
    end_time = cast(datetime, utc_array(end).item())
    if end_time < start_time:
        raise ValueError("结束时间不能早于开始时间")
    if not isinstance(step, timedelta) or step <= timedelta(0):
        raise ValueError("时间步长必须大于 0")
    duration = end_time - start_time
    if duration % step:
        raise ValueError("起止时间差必须能被时间步长整除")
    sample_count = duration // step + 1
    if sample_count > MAX_TIME_SERIES_SAMPLES:
        raise ValueError(f"单次{label}不能超过 {MAX_TIME_SERIES_SAMPLES:,} 个采样点")
    return start_time, end_time, tuple(start_time + index * step for index in range(sample_count))


@dataclass(frozen=True)
class PointTimeSeriesRequest:
    model: str
    start: datetime | str
    end: datetime | str
    step: timedelta
    altitude_km: float
    latitude: float
    longitude: float
    driver_mode: DriverMode | str = DriverMode.AUTOMATIC
    quality_policy: QualityPolicy = field(default_factory=QualityPolicy)
    driver_interpolation: DriverInterpolation | str = DriverInterpolation.STEP
    synchronize: bool = True
    chunk_size: int = 16_384
    model_options: Mapping[str, str] = field(default_factory=dict)
    times_utc: tuple[datetime, ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        start, end, times = inclusive_time_axis(self.start, self.end, self.step)

        scalar = SimulationRequest(
            model=self.model,
            time=start,
            altitude_km=self.altitude_km,
            latitude=self.latitude,
            longitude=self.longitude,
            driver_mode=self.driver_mode,
            quality_policy=self.quality_policy,
            driver_interpolation=self.driver_interpolation,
            synchronize=self.synchronize,
            chunk_size=self.chunk_size,
            model_options=self.model_options,
        )
        object.__setattr__(self, "start", start)
        object.__setattr__(self, "end", end)
        object.__setattr__(self, "altitude_km", float(scalar.altitude_km.item()))
        object.__setattr__(self, "latitude", float(scalar.latitude_deg.item()))
        object.__setattr__(self, "longitude", float(scalar.longitude_deg.item()))
        object.__setattr__(self, "driver_mode", scalar.driver_mode)
        object.__setattr__(self, "driver_interpolation", scalar.driver_interpolation)
        object.__setattr__(self, "model_options", MappingProxyType(dict(scalar.model_options)))
        object.__setattr__(self, "times_utc", times)

    @property
    def sample_count(self) -> int:
        return len(self.times_utc)

    def sampling_request(self) -> SimulationRequest:
        count = self.sample_count
        return SimulationRequest(
            model=self.model,
            time=np.asarray(self.times_utc, dtype=object),
            altitude_km=np.full(count, self.altitude_km),
            latitude=np.full(count, self.latitude),
            longitude=np.full(count, self.longitude),
            driver_mode=self.driver_mode,
            quality_policy=self.quality_policy,
            driver_interpolation=self.driver_interpolation,
            synchronize=self.synchronize,
            chunk_size=self.chunk_size,
            model_options=self.model_options,
        )
