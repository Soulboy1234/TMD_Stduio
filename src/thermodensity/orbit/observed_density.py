"""Frozen temporal density and optional model evaluation along a reference path."""

from datetime import datetime

from thermodensity.orbit.atmosphere import AtmosphereSample, PreparedEnvironment
from thermodensity.orbit.frames import EarthOrientation, geodetic
from thermodensity.orbit.reference_orbit import ReferenceOrbit, Table
from thermodensity.orbit.schemas import OrbitSeries


class DensitySeries:
    altitude_range_m = (0.0, 1e8)

    def __init__(self, source: OrbitSeries, table: Table, start: datetime, end: datetime):
        times, values = table
        self.start, self.end = times[0], times[-1]
        if not self.start <= start < end <= self.end:
            raise ValueError("密度序列未覆盖模拟起止 UTC，禁止外推")
        self.step = (times[1] - times[0]).total_seconds()
        self.offset = (start - self.start).total_seconds()
        self.values = values[:, 0]
        self.provenance: dict[str, object] = {
            "kind": "series",
            "series": source.model_dump(mode="json"),
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "count": len(times),
            "cadence_s": self.step,
            "unit": "kg/m3",
            "interpolation": "linear",
            "warnings": ["沿原路径按 UTC 线性取密度，轨道偏离后仍使用原序列，仅供回算。"],
        }

    def step_limit(self, t: float) -> float:
        # Hit each slope change without forcing a saved output or integrator restart.
        i = int(round((t + self.offset) * 1e6)) // round(self.step * 1e6)
        return (i + 1) * self.step - self.offset - t

    def sample(
        self, epoch: datetime, latitude_deg: float, longitude_deg: float, altitude_m: float
    ) -> AtmosphereSample:
        if not self.start <= epoch <= self.end:
            raise ValueError("密度序列不外推")
        dt = (epoch - self.start).total_seconds()
        i, rem = divmod(round(dt * 1e6), round(self.step * 1e6))
        q = self.values[i]
        if rem:
            q += (self.values[i + 1] - q) * (rem * 1e-6 / self.step)
        return AtmosphereSample(float(q))

    def breakpoints(self, start: datetime, end: datetime) -> tuple[datetime, ...]:
        return ()


class ReferenceAtmosphere:
    def __init__(
        self, inner: PreparedEnvironment, reference: ReferenceOrbit, eop: EarthOrientation
    ):
        self.inner, self.reference, self.eop = inner, reference, eop
        self.altitude_range_m = inner.altitude_range_m
        self.provenance: dict[str, object] = {
            **inner.provenance,
            "sampling_path": "reference",
            "sample_reference": reference.source.model_dump(mode="json"),
        }

    def breakpoints(self, start: datetime, end: datetime) -> tuple[datetime, ...]:
        return self.inner.breakpoints(start, end)

    def sample(
        self, epoch: datetime, latitude_deg: float, longitude_deg: float, altitude_m: float
    ) -> AtmosphereSample:
        lon, lat, h = geodetic(self.reference.fixed(epoch, self.eop)[:3])
        if not self.altitude_range_m[0] <= h <= self.altitude_range_m[1]:
            raise ValueError("参考轨道超出模型高度范围")
        return self.inner.sample(epoch, lat, lon, h)
