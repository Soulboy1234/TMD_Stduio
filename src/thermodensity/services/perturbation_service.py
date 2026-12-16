"""Quiet-reference runs and density perturbation on an existing time axis.

扰动值定义为当前结果减去平静参考结果。参考运行不复制、不插值当前驱动：
它把同一 ``SimulationRequest`` 的时空坐标原样保留，只把驱动模式换成 Manual，
把该模型实际使用的每个空间环境参数填成用户给定的常数，再让同一个模型内核
重新计算。模型声明为派生的参数（如 NRLMSIS 的 3 h ap 历史）不单独索取，
而是跟随其源驱动（日 Ap）的同一常数，表示该时段稳定的平均活动水平。
这样参考结果与当前结果的差异只来自驱动，且参考运行按 Manual 常量驱动单独
登记在运行历史里，可逐项复查。
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from thermodensity.core.schemas import (
    DensityField,
    DriverInterpolation,
    DriverMode,
    DriverTrace,
    FloatArray,
    SimulationRequest,
    SourceRecord,
)
from thermodensity.models.base import DriverRequirement, ModelMetadata
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.tmd_resnet.adapter import (
    NATIVE_SAMPLING,
    TmdResNet,
    native_replay_options,
)
from thermodensity.services.model_service import ModelService

#: 用户给定的常数不是观测，也不是预报或插值；质量策略不应把它当作缺测拦截。
QUIET_SOURCE = SourceRecord(
    "user",
    "quiet-reference",
    source_version="manual constant",
    quality_flags=("synthetic", "not_predicted", "not_interpolated"),
    interpolation_status="none",
    prediction_status="not_predicted",
)
#: 用户常数默认取窗口内中位数，dTc 的平静值按无磁暴修正取 0。
QUIET_ZERO_DRIVERS = frozenset({"dTc"})


@dataclass(frozen=True)
class ReferenceInput:
    """One space-environment input of the quiet reference, with its default."""

    name: str
    unit: str
    description: str
    minimum: float
    maximum: float
    width: int
    value: float
    #: 非空时该常量跟随同名的源驱动，不作为独立输入提交。
    derived_from: str | None = None


@dataclass(frozen=True)
class PerturbationStats:
    minimum: float
    maximum: float
    mean: float
    median: float
    rms: float


@dataclass(frozen=True)
class ReferenceRun:
    field: DensityField
    inputs: tuple[ReferenceInput, ...]


def requirements(metadata: ModelMetadata) -> dict[str, DriverRequirement]:
    return {item.name: item for item in (*metadata.required_drivers, *metadata.optional_drivers)}


def used_drivers(field: DensityField) -> tuple[str, ...]:
    """Parameters the kernel actually received, in provenance order."""
    return tuple(trace.parameter for trace in field.driver_metadata)


def reference_inputs(
    field: DensityField,
    traces: tuple[DriverTrace, ...],
    metadata: ModelMetadata,
) -> tuple[ReferenceInput, ...]:
    """One editable constant per driver the current run used, defaulted to its median.

    A driver declaring ``quiet_reference_from`` has no input of its own: its
    constant is copied from that source driver, because the quiet reference
    treats the derived quantity as a stable average of the same activity level.
    The copy happens after all defaults are known so the declaration does not
    depend on the order in which the kernel listed its drivers. Derivation is one
    level deep: a source that is missing from this run, or that is itself derived,
    leaves the requirement as an independent input rather than inventing a value.
    """
    declared = requirements(metadata)
    observed = {trace.parameter: trace for trace in traces if trace.model == field.model_id}
    names = used_drivers(field)
    values: dict[str, float] = {}
    derived: dict[str, str] = {}
    for name in names:
        requirement = declared[name]
        trace = observed.get(name)
        if trace and trace.spatial:
            default = trace.spatial.window_median
        else:
            default = float(np.median(np.asarray(trace.values, dtype=float))) if trace else 0.0
        if name in QUIET_ZERO_DRIVERS:
            default = 0.0
        default = min(max(default, requirement.minimum), requirement.maximum)
        values[name] = float(f"{default:.6g}")
        source = requirement.quiet_reference_from
        if (
            source is not None
            and source in names
            and source != name
            and declared[source].quiet_reference_from is None
        ):
            derived[name] = source
    for name, source in derived.items():
        values[name] = values[source]
    return tuple(
        ReferenceInput(
            name=name,
            unit=declared[name].unit,
            description=declared[name].description,
            minimum=declared[name].minimum,
            maximum=declared[name].maximum,
            width=declared[name].width,
            value=values[name],
            derived_from=derived.get(name),
        )
        for name in names
    )


def quiet_request(
    request: SimulationRequest, *, replay_options: Mapping[str, str] | None = None
) -> SimulationRequest:
    """Keep every coordinate and switch only the driver mode and mapping.

    ``storm_interp`` exists to blend two published samples; with constant drivers
    the blend is a no-op, so the reference keeps the same geomagnetic input as
    ``storm`` instead of claiming an interpolation that no longer happens.
    """
    options = dict(request.model_options)
    if replay_options:
        options.update(replay_options)
    if options.get("geomagnetic_activity") == "storm_interp":
        options["geomagnetic_activity"] = "storm"
    return SimulationRequest(
        model=request.model,
        time=request.time_utc,
        altitude_km=request.altitude_km,
        latitude=request.latitude_deg,
        longitude=request.longitude_deg,
        driver_mode=DriverMode.MANUAL,
        quality_policy=request.quality_policy,
        driver_interpolation=DriverInterpolation.STEP,
        synchronize=False,
        chunk_size=request.chunk_size,
        model_options=options,
    )


def _constant(value: Any, item: ReferenceInput) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{item.name} 的参考值不是数字") from error
    if not np.isfinite(number):
        raise ValueError(f"{item.name} 的参考值必须是有限数值")
    if not item.minimum <= number <= item.maximum:
        raise ValueError(
            f"{item.name} 的参考值需在 {item.minimum:g}–{item.maximum:g} {item.unit} 之间"
        )
    if item.name in QUIET_ZERO_DRIVERS and number != round(number):
        raise ValueError(f"{item.name} 的参考值须为整数 {item.unit}")
    return number


def resolve_inputs(
    inputs: tuple[ReferenceInput, ...], values: Mapping[str, Any]
) -> tuple[ReferenceInput, ...]:
    """Validate the posted numbers and return inputs carrying the values actually used.

    Derived inputs are never required; their constant always follows the source.
    A stale client that still posts one is accepted only when it repeats the
    derived value, so the panel cannot silently claim a value the run ignored.
    """
    missing = [
        item.name for item in inputs if item.derived_from is None and item.name not in values
    ]
    if missing:
        raise ValueError(f"缺少参考值：{'、'.join(missing)}")
    constants = {
        item.name: _constant(values[item.name], item)
        for item in inputs
        if item.derived_from is None
    }
    for item in inputs:
        source = item.derived_from
        if source is None:
            continue
        constants[item.name] = _constant(constants[source], item)
        if item.name in values and _constant(values[item.name], item) != constants[item.name]:
            raise ValueError(f"{item.name} 由 {source} 推导，不接受单独指定的参考值")
    return tuple(replace(item, value=constants[item.name]) for item in inputs)


def manual_values(
    request: SimulationRequest,
    metadata: ModelMetadata,
    inputs: tuple[ReferenceInput, ...],
) -> dict[str, ManualValue]:
    """Build constant Manual drivers on the model's own time tags."""
    declared = requirements(metadata)
    supplied: dict[str, ManualValue] = {}
    for item in inputs:
        requirement = declared[item.name]
        shape = request.shape + ((item.width,) if item.width > 1 else ())
        source = (
            QUIET_SOURCE
            if item.derived_from is None
            else replace(QUIET_SOURCE, source_version=f"manual constant from {item.derived_from}")
        )
        supplied[item.name] = ManualValue(
            np.full(shape, item.value, dtype=np.float64),
            item.unit,
            requirement.expected_tags(request),
            source,
        )
    return supplied


def _check_tmd_pair(
    field: DensityField, version: object, reference: Mapping[str, Any] | None
) -> None:
    """Compare actual execution records, independent of the two driver providers."""
    native_replay_options(field)
    if version != field.model_version or not isinstance(reference, Mapping):
        raise ValueError("TMD 参考模型版本或采样记录无法核实，请复核扰动值")
    for key in (
        *NATIVE_SAMPLING,
        "runtime",
        "chunk_size",
        "max_batch_rows",
        "mc_samples",
        "mc_seed",
    ):
        expected = field.calculation_metadata[key]
        if type(reference.get(key)) is not type(expected) or reference[key] != expected:
            raise ValueError(f"TMD 参考采样 {key} 缺失或与源运行不一致，请复核扰动值")


def validate_saved_tmd_pair(field: DensityField, reference: Mapping[str, Any] | None) -> None:
    """Check a saved reference history row without loading a model or changing old records."""
    if field.model_id != "tmd_resnet":
        return
    if (
        not reference
        or reference.get("model_id") != field.model_id
        or reference.get("status") != "success"
        or reference.get("driver_mode") != DriverMode.MANUAL
    ):
        raise ValueError("TMD 缺少有效的手工参考运行，请复核扰动值")
    _check_tmd_pair(field, reference.get("model_version"), reference.get("calculation_metadata"))


def perturbation_delta(current: DensityField, reference: DensityField) -> FloatArray:
    """Δρ = ρ − ρ_ref on identical coordinates."""
    if current.request.shape != reference.request.shape:
        raise ValueError("扰动计算要求当前结果与参考结果形状一致")
    for name in ("time_utc", "altitude_km", "latitude_deg", "longitude_deg"):
        if not np.array_equal(getattr(current.request, name), getattr(reference.request, name)):
            raise ValueError("扰动计算要求当前结果与参考结果使用同一 UTC 轴和空间坐标")
    if current.model_id != reference.model_id:
        raise ValueError("扰动计算要求当前结果与参考结果来自同一模型")
    if current.model_id == "tmd_resnet":
        _check_tmd_pair(current, reference.model_version, reference.calculation_metadata)
    return np.asarray(current.density_kg_m3, dtype=np.float64) - np.asarray(
        reference.density_kg_m3, dtype=np.float64
    )


def perturbation_stats(delta: FloatArray) -> PerturbationStats:
    values = np.asarray(delta, dtype=np.float64).ravel()
    return PerturbationStats(
        minimum=float(values.min()),
        maximum=float(values.max()),
        mean=float(values.mean()),
        median=float(np.median(values)),
        rms=float(np.sqrt(np.mean(values**2))),
    )


def run_reference(
    models: ModelService,
    field: DensityField,
    inputs: tuple[ReferenceInput, ...],
) -> ReferenceRun:
    """Recompute the same request with constant drivers and record it as a run."""
    adapter = models.registry.get(field.model_id)
    metadata = adapter.get_metadata()
    # The original request may have omitted batch_rows. Re-probing memory now
    # would assign different Dropout draws to points even with the same seed.
    replay = native_replay_options(field) if field.model_id == "tmd_resnet" else None
    if replay and isinstance(adapter, TmdResNet):
        adapter.check_replay_runtime(field.calculation_metadata["runtime"])
    request = quiet_request(field.request, replay_options=replay)
    supplied = manual_values(request, metadata, inputs)
    reference, _ = models.run_with_drivers(request, supplied)
    if replay:
        _check_tmd_pair(field, reference.model_version, reference.calculation_metadata)
    return ReferenceRun(reference, inputs)
