"""Freeze period drivers or uploaded series; validate pure model calls at every stage."""

import json
from dataclasses import asdict, replace
from datetime import datetime, timedelta
from itertools import pairwise
from threading import Event
from typing import TYPE_CHECKING, Literal

import numpy as np

from thermodensity.core.exceptions import ModelError, SimulationCancelled
from thermodensity.core.schemas import (
    DriverProvenance,
    ProvenanceStatus,
    QualityPolicy,
    SimulationRequest,
    SourceRecord,
)
from thermodensity.models.base import (
    ModelDrivers,
    ModelMetadata,
    ModelStatus,
    ResolvedDrivers,
    validate_altitude,
)
from thermodensity.models.drivers.interpolation import DAY
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.tmd_resnet.adapter import TmdOrbitSampler, TmdResNet
from thermodensity.models.tmd_resnet.features import HISTORY_NAMES, MINUTE, solar_tags
from thermodensity.models.tmd_resnet.screening import check_manual_fill
from thermodensity.orbit.atmosphere import (
    AtmosphereSample,
    ConstantEnvironment,
    PreparedEnvironment,
)
from thermodensity.orbit.schemas import (
    SYNTHETIC_CSV_DIGESTS,
    SYNTHETIC_DRIVER_SOURCE,
    DriverSnapshot,
    EnvironmentConfig,
    Parameter,
)
from thermodensity.orbit.spacecraft import ParameterSampler
from thermodensity.orbit.time_system import utc
from thermodensity.services.model_service import PreparedModel
from thermodensity.services.orbit_driver_quality import OrbitDriverQuality

if TYPE_CHECKING:
    from thermodensity.services.model_service import ModelService


def _bracket(stamp: datetime, left: datetime, cadence: timedelta) -> dict[str, object]:
    return {
        "left_utc": left.isoformat(),
        "right_utc": (left if stamp == left else left + cadence).isoformat(),
        "right_weight": (stamp - left) / cadence,
    }


def validate_forecast(config: EnvironmentConfig, window: tuple[datetime, datetime]) -> None:
    """Enforce issue-time policy on new computations, keeping legacy files readable."""
    if config.scenario != "forecast":
        return
    if config.driver_mode != "manual":
        # Freezing values today cannot prove they were available at issue time.
        raise ValueError(
            f"environment.forecast: {config.driver_mode} 无法核验签发时的驱动可得性，"
            "包括已冻结的快照。请提供 Manual 外部预报输入，或明确选择历史回算"
        )
    start, end = utc(window[0]), utc(window[1])
    if not config.valid_start <= start <= end <= config.valid_end:
        raise ValueError("environment.forecast: 预报有效期未覆盖请求的 UTC 窗口")
    if not config.drivers or any(not parts for _, parts in config.drivers):
        raise ValueError("environment.forecast: 请提供明确的 Manual 预报驱动")
    invalid_sources = {"", SYNTHETIC_DRIVER_SOURCE}
    if config.source.strip() in invalid_sources:
        raise ValueError("environment.forecast: 请填写外部预报来源，不能使用合成默认驱动")
    for name, parts in config.drivers:
        for part in parts:
            if part.source.strip() in invalid_sources:
                raise ValueError(f"environment.forecast: {name} 缺少来源或使用了合成默认驱动")
            if not part.unit.strip():
                raise ValueError(f"environment.forecast: {name} 缺少驱动单位")
            if (
                part.mode == "series"
                and not part.samples[0][0] <= start <= end <= part.samples[-1][0]
            ):
                raise ValueError(f"environment.forecast: {name} 序列未覆盖请求的 UTC 窗口")


class PreparedModelEnvironment:
    def __init__(
        self,
        models: "ModelService",
        config: EnvironmentConfig,
        window: tuple[datetime, datetime],
        cancelled: Event | None = None,
    ) -> None:
        self.models = models
        config = EnvironmentConfig.model_validate(config.model_dump())
        validate_forecast(config, window)
        assert config.model is not None
        self.cancelled = cancelled or Event()
        # SimulationRequest has a custom constructor; dataclasses.replace would
        # pass time_utc/latitude_deg instead of its time/latitude arguments.
        self.quality_policy = (
            QualityPolicy(**config.quality.model_dump())
            if config.quality
            else QualityPolicy(allow_predicted=config.scenario == "forecast")
        )
        self.resolver = models.resolver
        self.adapter = models.registry.get(config.model)
        self.metadata = self.adapter.get_metadata()
        metadata = self.metadata
        self.synchronize = bool(
            config.synchronize
            and config.driver_mode == "database"
            and not config.snapshot
            and metadata.database_sync_source
            and models.orbit_sync_allowed(config.model)
        )
        self.model_options = metadata.effective_orbit_options(
            config.driver_mode, config.model_options
        )
        if metadata.status not in {ModelStatus.AVAILABLE, ModelStatus.EXPERIMENTAL}:
            raise ValueError(f"environment.model: {metadata.status}; {metadata.license_status}")
        if not metadata.orbit_supported:
            raise ValueError(f"environment.model: {metadata.orbit_disabled_reason}")
        for option, selected in self.model_options.items():
            if selected not in metadata.model_options.get(option, ()):
                raise ValueError(f"environment.model_options: invalid {option}={selected}")
        self.driver_interpolation = (
            "linear" if self.model_options.get("geomagnetic_activity") == "storm_interp" else "step"
        )
        if config.driver_mode not in metadata.supported_driver_modes:
            raise ValueError("environment.driver_mode: unsupported by selected model")
        if self.driver_interpolation not in metadata.driver_interpolations:
            raise ValueError("environment: unsupported driver interpolation")
        self.tmd: TmdOrbitSampler | None = None
        # Orbits freeze native TMD nodes using step mode and interpolate
        # the resolved values here, never a second time in the provider.
        self.tmd_minute_linear = config.tmd_driver_interpolation in {"minute_linear", "linear"}
        self.tmd_solar_linear = config.tmd_driver_interpolation == "linear"
        if isinstance(self.adapter, TmdResNet):
            if "batch_rows" in self.model_options:
                raise ValueError("environment.model_options: batch_rows is a grid option")
            config = config.model_copy(update={"model_options": tuple(self.model_options.items())})
            self.tmd = TmdOrbitSampler(self.adapter.runtime, self.model_options)
        if config.driver_mode != "manual" and not config.snapshot:
            config = self._freeze(config, window)
        self.config = config
        if metadata.valid_altitude_range is None:
            raise ValueError("environment.model: model must declare altitude domain")
        self.altitude_range_m = (
            metadata.valid_altitude_range[0] * 1000,
            metadata.valid_altitude_range[1] * 1000,
        )
        requirements = {r.name: r for r in (*metadata.required_drivers, *metadata.optional_drivers)}
        self._requirements = requirements
        self.fields = (
            {s.name: s.components for s in config.snapshot}
            if config.driver_mode != "manual"
            else dict(config.drivers)
        )
        self._snapshot = {s.name: s for s in config.snapshot}
        self._quality = OrbitDriverQuality(config)
        if (
            not {r.name for r in metadata.required_drivers} <= self.fields.keys()
            or self.fields.keys() - requirements.keys()
        ):
            raise ValueError("environment.drivers: missing required or unknown driver fields")
        self._samplers = {
            key: tuple(ParameterSampler(p) for p in parts) for key, parts in self.fields.items()
        }
        self._stage_key: tuple[tuple[float, ...], ...] | None = None
        self._stage_values: ModelDrivers | None = None
        self._last_driver_key: tuple[object, ...] | None = None
        self._last_drivers: ResolvedDrivers | None = None
        self._breakpoints: set[datetime] = set()
        sampling_warnings: list[str] = []
        for name, parts in self.fields.items():
            spec = requirements[name]
            if len(parts) != spec.width:
                raise ValueError(f"environment.drivers.{name}: require {spec.width} component(s)")
            for sampler in self._samplers[name]:
                part = sampler.parameter
                if part.unit != spec.unit:
                    raise ValueError(f"environment.drivers.{name}: unit must be {spec.unit}")
                values = [part.value] if part.mode == "constant" else [v for _, v in part.samples]
                if any(v is None or not spec.minimum <= v <= spec.maximum for v in values):
                    raise ValueError(f"environment.drivers.{name}: outside model range")
                if (
                    config.driver_mode == "manual"
                    and name in metadata.orbit_integer_drivers
                    and any(v is not None and not v.is_integer() for v in values)
                ):
                    raise ValueError(f"environment.drivers.{name}: requires integer K")
                if config.driver_mode == "manual" and metadata.model_id == "tmd_resnet":
                    warning = check_manual_fill(
                        name, values, hypothetical=config.scenario == "hypothetical"
                    )
                    if warning:
                        sampling_warnings.append(warning)
                sampler.at(window[0])
                sampler.at(window[1])
                self._breakpoints.update(
                    t
                    for t in sampler.times
                    if not self.tmd
                    or config.driver_mode == "manual"
                    or not (t.second or t.microsecond)
                )
                if config.driver_mode != "manual":
                    if part.interpolation != self._interpolation(name) or part.mode != "series":
                        raise ValueError("environment.snapshot: inconsistent driver sampling")
                    if name in metadata.orbit_integer_drivers:
                        first = sampler.times[0]
                        midnight = first.replace(hour=0, minute=0, second=0, microsecond=0)
                        cadence = timedelta(seconds=metadata.orbit_driver_cadence_s or 0)
                        if (
                            not cadence
                            or (first - midnight) % cadence
                            or any(not value.is_integer() for _, value in part.samples)
                            or any(b - a != cadence for a, b in pairwise(sampler.times))
                        ):
                            raise ValueError(
                                f"environment.snapshot: {name} requires adjacent integer samples"
                            )
                    if self.tmd_minute_linear and part.interpolation == "linear":
                        first = sampler.times[0]
                        cadence = MINUTE if name in HISTORY_NAMES else DAY
                        if (
                            first.second
                            or first.microsecond
                            or (cadence == DAY and first != solar_tags(first)[0])
                            or any(
                                right - left != cadence for left, right in pairwise(sampler.times)
                            )
                        ):
                            raise ValueError(
                                "environment.snapshot: require adjacent UTC minutes or midnights"
                            )
        # Validate the actual components first. Keep old JSON snapshots readable,
        # but a new calculation cannot relabel the distributed synthetic files.
        if config.scenario != "hypothetical" and any(
            part.file_sha256 in SYNTHETIC_CSV_DIGESTS
            for _, parts in config.drivers
            for part in parts
        ):
            raise ValueError("合成示例不能标记为历史或预报")
        self._sources = {
            name: SourceRecord(
                "user",
                config.scenario,
                source_version=config.source,
                file_hash=parts[0].file_sha256,
                prediction_status="predicted" if config.scenario == "forecast" else "not_predicted",
            )
            for name, parts in self.fields.items()
        }
        # Days always affect tags and solar geometry; fine Manual breakpoints are added above.
        day = utc(window[0]).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        while day < window[1]:
            self._breakpoints.add(day)
            day += timedelta(days=1)
        self.provenance: dict[str, object] = {
            "metadata": asdict(metadata),
            "environment_snapshot": config.model_dump(mode="json"),
            "database_sync_allowed": self.synchronize,
            "quality_policy": asdict(self.quality_policy),
            "effective_model_options": self.model_options,
            "warnings": metadata.orbit_warnings,
            "driver_sampling": "prepared model-facing values sampled on request UTC; "
            "no repeated lag or averaging",
            "driver_mode": config.driver_mode,
            "native_validation": "existing point references only; "
            "along-track native V06 remains pending",
        }
        if self.tmd_minute_linear:
            solar_sampling = (
                "linear between adjacent UTC midnights"
                if self.tmd_solar_linear
                else "held by UTC day"
            )
            self.provenance["driver_sampling"] = (
                "TMD: linear between adjacent UTC minutes for current and six historical "
                "components of each OMNI minute driver in physical units; daily F10.7 and "
                f"81-day mean {solar_sampling}; no repeated lag or averaging"
            )
            sampling_warnings.append(
                "TMD 分钟驱动及历史窗口均值在相邻整分钟之间线性插值，"
                "使用下一分钟的观测。F10.7 及其 81 日均值"
                + (
                    "在相邻 UTC 零时之间分别线性插值。"
                    if self.tmd_solar_linear
                    else "按 UTC 日取值。"
                )
            )
        probe = min(timedelta(microseconds=123456), (window[1] - window[0]) / 2)
        for stamp in (window[0], window[0] + probe, window[1]):
            request, prepared = self._prepare(stamp, 0, 0, sum(self.altitude_range_m) / 2)
            if stamp == window[0]:
                # Validation sees every frozen source, including those outside
                # this probe's point evidence, for fresh and replayed snapshots.
                self.provenance["warnings"] = tuple(
                    dict.fromkeys(
                        metadata.orbit_warnings
                        + prepared.report.warnings
                        + tuple(sampling_warnings)
                    )
                )
            if self.tmd and stamp == window[0]:
                self.tmd.calculate(request, prepared.drivers)
                self.provenance["sampling"] = self.tmd.metadata
                # Screening evidence describes the entire frozen period. Keep it in
                # the snapshot and avoid decoding all minutes on every solver stage.
                self._snapshot = {
                    name: trace.model_copy(update={"method": None})
                    for name, trace in self._snapshot.items()
                }

    def _interpolation(self, name: str) -> Literal["step", "linear"]:
        if (
            self.driver_interpolation == "linear"
            or name in self.metadata.orbit_linear_drivers
            or self.tmd_solar_linear
            or (self.tmd_minute_linear and name in HISTORY_NAMES)
        ):
            return "linear"
        return "step"

    def _freeze(
        self, config: EnvironmentConfig, window: tuple[datetime, datetime]
    ) -> EnvironmentConfig:
        """Resolve source data once, at every native boundary, outside the integrator."""
        if self.cancelled.is_set():
            raise SimulationCancelled("轨道环境驱动冻结已取消")
        cadence = self.metadata.orbit_driver_cadence_s
        if not cadence:
            raise ValueError("environment.model: period driver sampling is not declared")
        start = utc(window[0]).replace(hour=0, minute=0, second=0, microsecond=0)
        step = timedelta(seconds=cadence)
        start += ((utc(window[0]) - start) // step) * step
        times = [start]
        while times[-1] < window[1]:
            times.append(times[-1] + step)
        if self.tmd and not self.tmd_minute_linear:
            # Current uses floor(t), but [t-h,t) starts/stops at ceil(t) on minute
            # labels. Preserve both sides without requiring data past the run.
            times = sorted(
                {window[0], window[1]}
                | {
                    node
                    for minute in times
                    for node in (minute, minute + timedelta(microseconds=1))
                    if window[0] <= node <= window[1]
                }
            )
        if self.tmd_minute_linear:
            # Keep native support points. Resolving the daily and minute groups
            # separately avoids requiring tomorrow's entire minute history.
            days = [solar_tags(start)[0]]
            while days[-1] < window[1]:
                days.append(days[-1] + DAY)
            if not self.tmd_solar_linear:
                # Held daily inputs need coverage only through the actual end,
                # even when the right-hand minute lies on tomorrow's midnight.
                days[-1] = window[1]
            requirements = self.metadata.required_drivers
            solar_meta = replace(
                self.metadata,
                required_drivers=tuple(r for r in requirements if r.name not in HISTORY_NAMES),
            )
            minute_meta = replace(
                self.metadata,
                required_drivers=tuple(r for r in requirements if r.name in HISTORY_NAMES),
            )
            solar, snapshots = self._freeze_nodes(config, solar_meta, days)
            resolved, minutes = self._freeze_nodes(config, minute_meta, times)
            if (
                solar.provider_id != resolved.provider_id
                or solar.provenance_status != ProvenanceStatus.COMPLETE
            ):
                raise ValueError("environment.snapshot: inconsistent TMD solar sources")
            snapshots.extend(minutes)
        else:
            resolved, snapshots = self._freeze_nodes(config, self.metadata, times)
        return config.model_copy(
            update={
                "snapshot": tuple(snapshots),
                "snapshot_provider": resolved.provider_id,
                "snapshot_status": resolved.provenance_status,
            }
        )

    def _freeze_nodes(
        self, config: EnvironmentConfig, metadata: ModelMetadata, times: list[datetime]
    ) -> tuple[ResolvedDrivers, list[DriverSnapshot]]:
        request = SimulationRequest(
            model=self.metadata.model_id,
            time=times,
            latitude=0,
            longitude=0,
            altitude_km=sum(self.metadata.valid_altitude_range or (0, 0)) / 2,
            driver_mode=config.driver_mode,
            driver_interpolation=self.driver_interpolation,
            model_options=self.model_options,
            synchronize=self.synchronize,
            quality_policy=self.quality_policy,
        )
        resolved = self.models.resolve_drivers(request, metadata, None, resolver=self.resolver)
        if self.cancelled.is_set():
            raise SimulationCancelled("轨道环境驱动冻结已取消")
        # Resolver checked every group's values, source quality, units and tags.
        # For split grids the adapter validates the combined inputs in _prepare.
        if metadata is self.metadata:
            self.models.validate_resolved(self.adapter, request, resolved)
        snapshots = []
        for trace in resolved.provenance:
            values = np.asarray(resolved.values[trace.parameter]).reshape(len(times), -1)
            snapshots.append(
                DriverSnapshot(
                    name=trace.parameter,
                    sources=trace.sources,
                    method=trace.method,
                    components=tuple(
                        Parameter(
                            mode="series",
                            unit=trace.unit,
                            source=f"frozen {resolved.provider_id}",
                            interpolation=self._interpolation(trace.parameter),
                            samples=tuple(zip(times, values[:, column].tolist(), strict=True)),
                        )
                        for column in range(values.shape[1])
                    ),
                )
            )
        return resolved, snapshots

    def _request(
        self, stamp: datetime, latitude: float, longitude: float, altitude_m: float
    ) -> SimulationRequest:
        return SimulationRequest(
            model=self.metadata.model_id,
            time=stamp,
            altitude_km=altitude_m / 1000,
            latitude=latitude,
            longitude=longitude,
            driver_mode=self.config.driver_mode,
            driver_interpolation=self.driver_interpolation,
            synchronize=False,
            model_options=self.model_options,
            quality_policy=self.quality_policy,
        )

    def _prepare(
        self, stamp: datetime, latitude: float, longitude: float, altitude_m: float
    ) -> tuple[SimulationRequest, "PreparedModel"]:
        request = self._request(stamp, latitude, longitude, altitude_m)
        manual = {}
        driver_key: list[object] = []
        for name in self.fields:
            spec = self._requirements[name]
            integer = name in self.metadata.orbit_integer_drivers
            values = [sampler.at(stamp, integer=integer) for sampler in self._samplers[name]]
            tags = spec.time_tags(request.time_utc.item())
            driver_key.append((name, tuple(values), tags))
            manual[name] = ManualValue(
                values[0] if spec.width == 1 else values,
                spec.unit,
                tags if spec.tag_count > 1 else tags[0],
                self._sources[name],
            )
        key = tuple(driver_key)
        if key == self._last_driver_key and self._last_drivers is not None:
            # Only exact frozen values + model time tags are reusable, never density.
            # Geometry and model-specific rules must still pass for this new stage.
            geometry = validate_altitude(request, self.metadata)
            if not geometry.allowed:
                raise ModelError("; ".join(geometry.errors))
            drivers = self._last_drivers
        else:
            if self.config.driver_mode == "manual":
                drivers = self.models.resolve_drivers(
                    request, self.metadata, manual, resolver=self.resolver
                )
            else:
                drivers = ResolvedDrivers(
                    {name: np.asarray(value.values, dtype=float) for name, value in manual.items()},
                    request.driver_mode,
                    self.config.snapshot_provider or "frozen",
                    tuple(
                        DriverProvenance(
                            name,
                            self._requirements[name].unit,
                            self._requirements[name].expected_tags(request),
                            tuple(
                                replace(
                                    source,
                                    interpolation_status="time_linear"
                                    if self.driver_interpolation == "linear"
                                    else "model_linear",
                                    quality_flags=tuple(
                                        sorted(
                                            source.quality_conditions()
                                            | {
                                                "time_linear"
                                                if self.driver_interpolation == "linear"
                                                else "model_linear"
                                            }
                                        )
                                    ),
                                )
                                if self.driver_interpolation == "linear"
                                or name in self.metadata.orbit_linear_drivers
                                else source
                                for source in self._snapshot[name].sources
                            ),
                            self._snapshot[name].method,
                        )
                        for name in manual
                    ),
                    self.config.snapshot_status,
                )
                self.resolver._validate(request, self.metadata, drivers)
            self._last_driver_key, self._last_drivers = key, drivers
        report = self.models.validate_resolved(self.adapter, request, drivers)
        prepared = PreparedModel(self.adapter, drivers, report)
        return request, prepared

    def sample_stage(
        self, epoch: datetime, latitude_deg: float, longitude_deg: float, altitude_m: float
    ) -> AtmosphereSample:
        """DOP853 trials need density only. Saved samples always rebuild full UTC evidence."""
        if not self.tmd:
            return self.sample(epoch, latitude_deg, longitude_deg, altitude_m)
        if not self.config.valid_start <= epoch <= self.config.valid_end:
            raise ValueError(f"environment: no frozen coverage at {epoch.isoformat()}")
        # TMD's 58 model-facing values have already been lagged and averaged.
        # Reuse only validated numeric inputs, never timestamps, provenance or density.
        key = tuple(tuple(s.at(epoch) for s in group) for group in self._samplers.values())
        changed = self._stage_key != key
        if changed and not self.tmd_minute_linear:
            request, prepared = self._prepare(epoch, latitude_deg, longitude_deg, altitude_m)
            self._stage_values = ModelDrivers(prepared.drivers.values)
        else:
            request = self._request(epoch, latitude_deg, longitude_deg, altitude_m)
            geometry = validate_altitude(request, self.metadata)
            if not geometry.allowed:
                raise ModelError("; ".join(geometry.errors))
            if changed:
                # All bracketing database nodes and their sources were validated
                # before propagation. A blend stays in range. Encode checks each
                # input again without rebuilding provenance on every trial.
                self._stage_values = ModelDrivers(
                    {
                        name: np.asarray(values[0] if len(values) == 1 else values, dtype=float)
                        for name, values in zip(self._samplers, key, strict=True)
                    }
                )
        self._stage_key = key
        assert self._stage_values is not None
        field = self.tmd.calculate(request, self._stage_values)
        return AtmosphereSample(float(np.asarray(field.density_kg_m3)))

    def sample(
        self, epoch: datetime, latitude_deg: float, longitude_deg: float, altitude_m: float
    ) -> AtmosphereSample:
        if not self.config.valid_start <= epoch <= self.config.valid_end:
            raise ValueError(f"environment: no frozen coverage at {epoch.isoformat()}")
        request, prepared = self._prepare(epoch, latitude_deg, longitude_deg, altitude_m)
        evaluator = self.tmd or prepared.adapter
        field = evaluator.calculate(request, prepared.drivers)
        if field.request is not request or field.model_version != self.metadata.model_version:
            raise ValueError("environment: adapter returned inconsistent request or version")
        density = float(np.asarray(field.density_kg_m3))
        if not np.isfinite(density) or density <= 0:
            raise ValueError(f"environment: invalid model density at {epoch.isoformat()}")
        traces = {}
        for trace in prepared.drivers.provenance:
            traces[trace.parameter] = {
                "value": prepared.drivers.values[trace.parameter].tolist(),
                "unit": trace.unit,
                "time_tags": [str(t) for t in np.asarray(trace.time_tags).ravel()],
                **self._quality.at(
                    trace,
                    request.time_utc.item(),
                    linear=self._interpolation(trace.parameter) == "linear",
                ),
                "source_ref": f"environment_snapshot.json:{trace.parameter}",
            }
            if self.config.manual_csv:
                traces[trace.parameter]["sampling"] = [
                    sampler.sampling_at(epoch) for sampler in self._samplers[trace.parameter]
                ]
        if "model_time" in field.calculation_metadata:
            traces["_model_evaluation"] = field.calculation_metadata["model_time"]
        if self.tmd_minute_linear:
            stamp = request.time_utc.item()
            left = stamp.replace(second=0, microsecond=0)
            traces["_tmd_minute_sampling"] = _bracket(stamp, left, MINUTE)
            if self.tmd_solar_linear:
                traces["_tmd_solar_sampling"] = _bracket(stamp, solar_tags(stamp)[0], DAY)
        return AtmosphereSample(
            density,
            json.dumps(traces, sort_keys=True),
            None if field.density_std_kg_m3 is None else float(np.asarray(field.density_std_kg_m3)),
        )

    def breakpoints(self, start: datetime, end: datetime) -> tuple[datetime, ...]:
        return tuple(sorted(t for t in self._breakpoints if start < t < end))


def prepare_environment(
    models: "ModelService",
    config: EnvironmentConfig,
    window: tuple[datetime, datetime],
    cancelled: Event | None = None,
) -> PreparedEnvironment:
    if config.kind == "constant":
        assert config.density_kg_m3 is not None
        return ConstantEnvironment(config.density_kg_m3, config.source)
    return PreparedModelEnvironment(models, config, window, cancelled)
