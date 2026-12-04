"""Fixed-longitude and fixed-latitude density sections on an explicit UTC axis."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from types import MappingProxyType
from typing import Literal

import numpy as np

from thermodensity.core.grid import GlobalGrid
from thermodensity.core.schemas import (
    DriverInterpolation,
    DriverMode,
    FloatArray,
    QualityPolicy,
    SimulationRequest,
)
from thermodensity.core.time_series import inclusive_time_axis

SectionAxis = Literal["latitude", "longitude"]
#: 时间采样上限沿用点时间序列的 10,000；二维剖面再限制总点数，避免一次提交过大任务。
MAX_SECTION_SAMPLES = 200_000


@dataclass(frozen=True)
class SectionTimeSeriesRequest:
    """A two-dimensional UTC section along one fixed meridian or parallel.

    ``axis`` names the varying coordinate. ``axis="latitude"`` fixes the longitude
    and samples every latitude of the selected grid; ``axis="longitude"`` fixes the
    latitude and samples every longitude. The resulting broadcast shape is
    ``(time, axis)``.
    """

    model: str
    start: datetime | str
    end: datetime | str
    step: timedelta
    altitude_km: float
    axis: SectionAxis | str
    fixed: float
    resolution_deg: int = 2
    driver_mode: DriverMode | str = DriverMode.AUTOMATIC
    quality_policy: QualityPolicy = field(default_factory=QualityPolicy)
    driver_interpolation: DriverInterpolation | str = DriverInterpolation.STEP
    synchronize: bool = True
    chunk_size: int = 16_384
    model_options: Mapping[str, str] = field(default_factory=dict)
    times_utc: tuple[datetime, ...] = field(init=False, repr=False, compare=False)
    axis_values: FloatArray = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.axis not in ("latitude", "longitude"):
            raise ValueError("剖面方向必须是 latitude 或 longitude")
        axis = self.axis
        if isinstance(self.resolution_deg, bool) or self.resolution_deg not in (1, 2, 5):
            raise ValueError("剖面格点分辨率必须为 5°、2° 或 1°")
        fixed = float(self.fixed)
        if axis == "latitude":
            if not -180 <= fixed <= 180:
                raise ValueError("固定经度必须在 -180° 至 +180° 之间")
        elif not -90 <= fixed <= 90:
            raise ValueError("固定纬度必须在 -90° 至 +90° 之间")
        start, end, times = inclusive_time_axis(
            self.start, self.end, self.step, label="时变剖面的时间采样"
        )
        grid = GlobalGrid(self.resolution_deg)
        values = grid.latitude if axis == "latitude" else grid.longitude
        total = len(times) * values.size
        if total > MAX_SECTION_SAMPLES:
            raise ValueError(
                f"单次时变剖面不能超过 {MAX_SECTION_SAMPLES:,} 个采样点"
                f"（时间 × 剖面格点），当前为 {total:,} 个"
            )
        scalar = SimulationRequest(
            model=self.model,
            time=start,
            altitude_km=self.altitude_km,
            latitude=0.0 if axis == "latitude" else fixed,
            longitude=fixed if axis == "latitude" else 0.0,
            driver_mode=self.driver_mode,
            quality_policy=self.quality_policy,
            driver_interpolation=self.driver_interpolation,
            synchronize=self.synchronize,
            chunk_size=self.chunk_size,
            model_options=self.model_options,
        )
        object.__setattr__(self, "start", start)
        object.__setattr__(self, "end", end)
        object.__setattr__(self, "axis", axis)
        object.__setattr__(self, "fixed", fixed)
        object.__setattr__(self, "altitude_km", float(scalar.altitude_km.item()))
        object.__setattr__(self, "driver_mode", scalar.driver_mode)
        object.__setattr__(self, "driver_interpolation", scalar.driver_interpolation)
        object.__setattr__(self, "model_options", MappingProxyType(dict(scalar.model_options)))
        object.__setattr__(self, "times_utc", times)
        object.__setattr__(self, "axis_values", values)

    @property
    def time_count(self) -> int:
        return len(self.times_utc)

    @property
    def axis_count(self) -> int:
        return int(self.axis_values.size)

    @property
    def sample_count(self) -> int:
        return self.time_count * self.axis_count

    def sampling_request(self) -> SimulationRequest:
        """Broadcast the UTC axis against the section line as ``(time, axis)``."""
        times = np.asarray(self.times_utc, dtype=object)[:, None]
        count = self.time_count
        if self.axis == "latitude":
            latitude = self.axis_values[None, :]
            longitude = np.full((count, 1), self.fixed)
        else:
            latitude = np.full((count, 1), self.fixed)
            longitude = self.axis_values[None, :]
        return SimulationRequest(
            model=self.model,
            time=times,
            altitude_km=np.full((count, 1), self.altitude_km),
            latitude=latitude,
            longitude=longitude,
            driver_mode=self.driver_mode,
            quality_policy=self.quality_policy,
            driver_interpolation=self.driver_interpolation,
            synchronize=self.synchronize,
            chunk_size=self.chunk_size,
            model_options=self.model_options,
        )
