"""The model adapter interface and the contract for resolved model drivers."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Protocol, cast

import numpy as np

from thermodensity.core.schemas import (
    DensityField,
    DriverInterpolation,
    DriverProvenance,
    DriverTrace,
    FloatArray,
    ProvenanceStatus,
    SimulationRequest,
    SpatialDriverSummary,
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
    #: 平静参考运行中，该驱动的常数取自同一次运行里的另一驱动而不是单独输入。
    #: 只用于合成参考：例如 NRLMSIS 的 3 h ap 历史取自日 Ap 常数，表示稳定的
    #: 平均活动水平，不代表实际观测到的历史过程；为空时仍是独立输入。
    quiet_reference_from: str | None = None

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
    driver_interpolations: tuple[DriverInterpolation, ...] = (DriverInterpolation.STEP,)
    provenance_capability: ProvenanceStatus = ProvenanceStatus.PARTIAL
    model_options: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    orbit_supported: bool = False
    orbit_disabled_reason: str = "沿轨亚秒求值与冻结驱动能力尚未验证"
    orbit_model_options: Mapping[str, str] = field(default_factory=dict)
    orbit_warnings: tuple[str, ...] = ()
    # Native UTC snapshot cadence and model-defined interpolation/rounding rules.
    orbit_driver_cadence_s: int | None = None
    orbit_linear_drivers: tuple[str, ...] = ()
    orbit_integer_drivers: tuple[str, ...] = ()
    default_driver_mode: DriverMode = DriverMode.AUTOMATIC
    default_database_interpolation: DriverInterpolation = DriverInterpolation.STEP
    # Only Database providers with a project-managed gap-filling route opt in.
    database_sync_source: str | None = None
    option_modes: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    def effective_orbit_options(
        self, mode: str, supplied: tuple[tuple[str, str], ...]
    ) -> dict[str, str]:
        """Merge applicable defaults, retaining explicit options on frozen inputs."""
        defaults = {
            key: value
            for key, value in self.orbit_model_options.items()
            if key not in self.option_modes or mode in self.option_modes[key]
        }
        return defaults | dict(supplied)

    @property
    def selectable_options(self) -> dict[str, tuple[str, ...]]:
        """Keep engine and replay parameters out of both simulator forms."""
        return {
            name: choices
            for name, choices in self.model_options.items()
            if name not in {"time_sampling", "batch_rows"}
        }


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
            ("substituted", "射电暴替换"),
            ("predicted", "预报"),
            ("stale", "刷新后仍过期"),
        )
        warnings = []
        for trace in self.provenance:
            flags: set[str] = set()
            for source in trace.sources:
                flags.update(source.quality_conditions())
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


def driver_traces(
    model: str, request: SimulationRequest, drivers: ResolvedDrivers
) -> tuple[DriverTrace, ...]:
    """Reduce resolved drivers to one curve per parameter along the UTC axis.

    Broadcast requests keep time on axis 0 for both ``(time,)`` series and
    ``(time, axis)`` sections. Collapse repeated spatial values exactly. Manual
    arrays may instead vary with position, including in historical records.
    Summarize each component separately and keep the full-window median for
    the constant reference, which cannot be recovered from per-time medians.
    """
    samples = request.shape[0]
    times = np.asarray(request.time_utc).reshape(samples, -1)[:, 0]
    traces = []
    for provenance in drivers.provenance:
        values = np.asarray(drivers.values[provenance.parameter], dtype=np.float64)
        trailing = values.shape[len(request.shape) :]
        rows = values.reshape((samples, -1, *trailing))
        spatial = None
        if rows.shape[1] > 1 and np.any(rows != rows[:, :1]):
            curve = np.median(rows, axis=1)
            spatial = SpatialDriverSummary(
                positions=rows.shape[1],
                minimum=rows.min(axis=1),
                maximum=rows.max(axis=1),
                window_median=float(np.median(rows)),
            )
        else:
            curve = rows[:, 0].copy()
        traces.append(
            DriverTrace(model, provenance.parameter, provenance.unit, times.copy(), curve, spatial)
        )
    return tuple(traces)
