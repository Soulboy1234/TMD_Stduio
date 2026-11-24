"""Fixed-location sampling on an explicit, inclusive UTC time axis."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from types import MappingProxyType
from typing import cast

import numpy as np

from thermodensity.core.schemas import DriverMode, QualityPolicy, SimulationRequest, utc_array

MAX_TIME_SERIES_SAMPLES = 10_000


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
    synchronize: bool = True
    chunk_size: int = 16_384
    model_options: Mapping[str, str] = field(default_factory=dict)
    times_utc: tuple[datetime, ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        start = cast(datetime, utc_array(self.start).item())
        end = cast(datetime, utc_array(self.end).item())
        if end < start:
            raise ValueError("结束时间不能早于开始时间")
        if not isinstance(self.step, timedelta) or self.step <= timedelta(0):
            raise ValueError("时间步长必须大于 0")
        duration = end - start
        if duration % self.step:
            raise ValueError("起止时间差必须能被时间步长整除")
        sample_count = duration // self.step + 1
        if sample_count > MAX_TIME_SERIES_SAMPLES:
            raise ValueError(f"单次时间序列不能超过 {MAX_TIME_SERIES_SAMPLES:,} 个采样点")

        scalar = SimulationRequest(
            model=self.model,
            time=start,
            altitude_km=self.altitude_km,
            latitude=self.latitude,
            longitude=self.longitude,
            driver_mode=self.driver_mode,
            quality_policy=self.quality_policy,
            synchronize=self.synchronize,
            chunk_size=self.chunk_size,
            model_options=self.model_options,
        )
        times = tuple(start + index * self.step for index in range(sample_count))
        object.__setattr__(self, "start", start)
        object.__setattr__(self, "end", end)
        object.__setattr__(self, "altitude_km", float(scalar.altitude_km.item()))
        object.__setattr__(self, "latitude", float(scalar.latitude_deg.item()))
        object.__setattr__(self, "longitude", float(scalar.longitude_deg.item()))
        object.__setattr__(self, "driver_mode", scalar.driver_mode)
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
            synchronize=self.synchronize,
            chunk_size=self.chunk_size,
            model_options=self.model_options,
        )
