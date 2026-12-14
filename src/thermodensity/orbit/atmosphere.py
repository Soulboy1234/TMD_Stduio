"""Prepared environment protocol: pure stage evaluation, no storage or networking."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class AtmosphereSample:
    density_kg_m3: float
    drivers: str = "{}"  # canonical JSON of actual model inputs and quality/source references
    density_std_kg_m3: float | None = None


class PreparedEnvironment(Protocol):
    @property
    def altitude_range_m(self) -> tuple[float, float]: ...

    @property
    def provenance(self) -> dict[str, object]: ...

    def sample(
        self, epoch: datetime, latitude_deg: float, longitude_deg: float, altitude_m: float
    ) -> AtmosphereSample: ...

    def breakpoints(self, start: datetime, end: datetime) -> tuple[datetime, ...]: ...


@dataclass(frozen=True)
class ConstantEnvironment:
    density_kg_m3: float
    source: str
    altitude_range_m: tuple[float, float] = (0, 1e8)

    @property
    def provenance(self) -> dict[str, object]:
        return {
            "kind": "constant",
            "scenario": "hypothetical",
            "source": self.source,
            "density_kg_m3": self.density_kg_m3,
        }

    def sample(
        self, epoch: datetime, latitude_deg: float, longitude_deg: float, altitude_m: float
    ) -> AtmosphereSample:
        return AtmosphereSample(self.density_kg_m3)

    def breakpoints(self, start: datetime, end: datetime) -> tuple[datetime, ...]:
        return ()
