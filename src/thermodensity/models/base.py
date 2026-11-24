"""The model adapter interface and the contract for resolved model drivers."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Protocol, cast

import numpy as np

from thermodensity.core.schemas import (
    DensityField,
    DriverProvenance,
    FloatArray,
    ProvenanceStatus,
    SimulationRequest,
    TimeArray,
)
from thermodensity.core.schemas import (
    DriverMode as DriverMode,
)


class ModelStatus(StrEnum):
    AVAILABLE = "available"
    EXPERIMENTAL = "experimental"
    UNAVAILABLE = "unavailable"
    LICENSE_PENDING = "license_pending"


@dataclass(frozen=True)
class DriverRequirement:
    name: str
    unit: str
    description: str
    time_tags: Callable[[datetime], tuple[datetime, ...]]
    minimum: float
    maximum: float
    width: int = 1
    tag_count: int = 1

    def expected_tags(self, request: SimulationRequest) -> TimeArray:
        times = request.time_utc
        tags = {
            time: self.time_tags(time) for time in set(cast(list[datetime], times.ravel().tolist()))
        }
        shape = times.shape + ((self.tag_count,) if self.tag_count > 1 else ())
        output = np.empty(shape, dtype=object)
        for index in np.ndindex(times.shape):
            expected = tags[cast(datetime, times[index])]
            output[index] = expected if self.tag_count > 1 else expected[0]
        return output


@dataclass(frozen=True)
class ModelMetadata:
    model_id: str
    model_name: str
    model_version: str
    package_name: str | None
    source_code: str
    reference: str
    valid_altitude_range: tuple[float, float] | None
    required_drivers: tuple[DriverRequirement, ...]
    supported_driver_modes: frozenset[DriverMode]
    optional_drivers: tuple[DriverRequirement, ...] = ()
    available_outputs: tuple[str, ...] = ("density",)
    license_status: str = "unknown"
    validation_status: str = "pending"
    status: ModelStatus = ModelStatus.EXPERIMENTAL
    package_version: str | None = None
    native_automatic_supported: bool = False
    driver_provider: str = "unknown"
    provenance_capability: ProvenanceStatus = ProvenanceStatus.PARTIAL
    model_options: Mapping[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class ModelDrivers:
    values: Mapping[str, FloatArray]


@dataclass(frozen=True)
class ResolvedDrivers(ModelDrivers):
    mode: DriverMode
    provider_id: str
    provenance: tuple[DriverProvenance, ...]
    provenance_status: ProvenanceStatus

    def quality_warnings(self) -> tuple[str, ...]:
        """Summarize recorded driver conditions after the quality policy accepts them."""
        labels = (
            ("provisional", "临时"),
            ("quicklook", "快报"),
            ("interpolated", "插值"),
            ("predicted", "预报"),
            ("stale", "刷新后仍过期"),
        )
        warnings = []
        for trace in self.provenance:
            flags: set[str] = set()
            for source in trace.sources:
                flags.update(source.quality_flags)
                if source.interpolation_status == "filled":
                    flags.add("interpolated")
                if source.prediction_status == "predicted":
                    flags.add("predicted")
            conditions = "、".join(label for flag, label in labels if flag in flags)
            if conditions:
                warnings.append(f"{trace.parameter} 驱动：{conditions}")
        return tuple(warnings)


@dataclass(frozen=True)
class ValidationReport:
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def allowed(self) -> bool:
        return not self.errors


class DensityModel(Protocol):
    def get_metadata(self) -> ModelMetadata: ...

    def validate_inputs(
        self, request: SimulationRequest, drivers: ResolvedDrivers
    ) -> ValidationReport: ...

    def calculate(self, request: SimulationRequest, drivers: ResolvedDrivers) -> DensityField: ...


def validate_altitude(request: SimulationRequest, metadata: ModelMetadata) -> ValidationReport:
    bounds = metadata.valid_altitude_range
    if bounds is not None and np.any(
        (request.altitude_km < bounds[0]) | (request.altitude_km > bounds[1])
    ):
        return ValidationReport((f"{metadata.model_id} requires {bounds[0]}–{bounds[1]} km",))
    return ValidationReport()
