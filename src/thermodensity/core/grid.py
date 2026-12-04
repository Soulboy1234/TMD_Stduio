"""Fixed-time, fixed-altitude global samples in latitude-major order."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import cast

import numpy as np

from thermodensity.core.schemas import (
    DriverInterpolation,
    DriverMode,
    FloatArray,
    QualityPolicy,
    SimulationRequest,
)

COORDINATE_SYSTEM = "WGS84 geodetic latitude/longitude, geometric altitude"


@dataclass(frozen=True)
class GlobalGrid:
    resolution_deg: int = 2
    latitude: FloatArray = field(init=False, repr=False, compare=False)
    longitude: FloatArray = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if isinstance(self.resolution_deg, bool) or self.resolution_deg not in (1, 2, 5):
            raise ValueError("Global grid resolution must be 5, 2 or 1 degrees")
        for name, start, stop in (("latitude", -90, 91), ("longitude", -180, 180)):
            axis = np.arange(start, stop, self.resolution_deg, dtype=np.float64)
            axis.setflags(write=False)
            object.__setattr__(self, name, axis)

    @property
    def shape(self) -> tuple[int, int]:
        return self.latitude.size, self.longitude.size

    @property
    def size(self) -> int:
        return self.latitude.size * self.longitude.size

    def description(self) -> dict[str, object]:
        return {
            "coordinate_system": COORDINATE_SYSTEM,
            "resolution_deg": self.resolution_deg,
            "dimension_order": ["latitude", "longitude"],
            "latitude": self.latitude.tolist(),
            "longitude": self.longitude.tolist(),
        }


@dataclass(frozen=True)
class GridRequest:
    model: str
    time: datetime | str
    altitude_km: float
    grid: GlobalGrid = field(default_factory=GlobalGrid)
    driver_mode: DriverMode | str = DriverMode.AUTOMATIC
    quality_policy: QualityPolicy = field(default_factory=QualityPolicy)
    driver_interpolation: DriverInterpolation | str = DriverInterpolation.STEP
    synchronize: bool = True
    chunk_size: int = 1024
    model_options: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        scalar = self.point_request()
        if scalar.shape:
            raise ValueError("A global grid requires a scalar UTC time and altitude")
        object.__setattr__(self, "time", scalar.time_utc.item())
        object.__setattr__(self, "altitude_km", float(scalar.altitude_km.item()))
        object.__setattr__(self, "driver_mode", scalar.driver_mode)
        object.__setattr__(self, "driver_interpolation", scalar.driver_interpolation)
        object.__setattr__(self, "model_options", MappingProxyType(dict(scalar.model_options)))

    @property
    def time_utc(self) -> datetime:
        return cast(datetime, self.time)

    def point_request(
        self, latitude: FloatArray | float = 0.0, longitude: FloatArray | float = 0.0
    ) -> SimulationRequest:
        return SimulationRequest(
            model=self.model,
            time=self.time,
            altitude_km=self.altitude_km,
            latitude=latitude,
            longitude=longitude,
            driver_mode=self.driver_mode,
            quality_policy=self.quality_policy,
            driver_interpolation=self.driver_interpolation,
            synchronize=self.synchronize,
            chunk_size=self.chunk_size,
            model_options=self.model_options,
        )

    def field_request(self) -> SimulationRequest:
        return self.point_request(self.grid.latitude[:, None], self.grid.longitude[None, :])
