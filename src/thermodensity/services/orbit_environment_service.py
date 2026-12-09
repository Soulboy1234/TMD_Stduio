"""Freeze model-facing Manual series once; reuse ModelService validation at each stage."""

import json
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import numpy as np

from thermodensity.core.exceptions import ModelError
from thermodensity.core.schemas import SimulationRequest, SourceRecord
from thermodensity.models.base import ModelStatus, ResolvedDrivers, validate_altitude
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.orbit.atmosphere import (
    AtmosphereSample,
    ConstantEnvironment,
    PreparedEnvironment,
)
from thermodensity.orbit.schemas import EnvironmentConfig
from thermodensity.orbit.spacecraft import ParameterSampler, sample
from thermodensity.orbit.time_system import utc
from thermodensity.services.model_service import PreparedModel

if TYPE_CHECKING:
    from thermodensity.services.model_service import ModelService


class PreparedModelEnvironment:
    def __init__(
        self, models: "ModelService", config: EnvironmentConfig, window: tuple[datetime, datetime]
    ) -> None:
        assert config.model is not None
        self.models, self.config = models, config
        self.resolver = models.resolver
        self.adapter = models.registry.get(config.model)
        self.metadata = self.adapter.get_metadata()
        metadata = self.metadata
        self.model_options = dict(metadata.orbit_model_options) | dict(config.model_options)
        if metadata.status not in {ModelStatus.AVAILABLE, ModelStatus.EXPERIMENTAL}:
            raise ValueError(f"environment.model: {metadata.status}; {metadata.license_status}")
        if not metadata.orbit_supported:
            raise ValueError(f"environment.model: {metadata.orbit_disabled_reason}")
        if config.driver_mode != "manual":
            raise ValueError(
                "environment.driver_mode: orbit requires frozen Manual inputs; "
                "Automatic/Database snapshots are not implemented"
            )
        if metadata.valid_altitude_range is None:
            raise ValueError("environment.model: model must declare altitude domain")
        self.altitude_range_m = (
            metadata.valid_altitude_range[0] * 1000,
            metadata.valid_altitude_range[1] * 1000,
        )
        requirements = {r.name: r for r in (*metadata.required_drivers, *metadata.optional_drivers)}
        self._requirements = requirements
        self.fields = dict(config.drivers)
        if (
            not {r.name for r in metadata.required_drivers} <= self.fields.keys()
            or self.fields.keys() - requirements.keys()
        ):
            raise ValueError("environment.drivers: missing required or unknown driver fields")
        self._samplers = {
            key: tuple(ParameterSampler(p) for p in parts) for key, parts in self.fields.items()
        }
        self._last_driver_key: tuple[object, ...] | None = None
        self._last_drivers: ResolvedDrivers | None = None
        self._breakpoints: set[datetime] = set()
        for name, parts in self.fields.items():
            spec = requirements[name]
            if len(parts) != spec.width:
                raise ValueError(f"environment.drivers.{name}: require {spec.width} component(s)")
            for part in parts:
                if part.unit != spec.unit:
                    raise ValueError(f"environment.drivers.{name}: unit must be {spec.unit}")
                values = [part.value] if part.mode == "constant" else [v for _, v in part.samples]
                if any(v is None or not spec.minimum <= v <= spec.maximum for v in values):
                    raise ValueError(f"environment.drivers.{name}: outside model range")
                sample(part, window[0])
                sample(part, window[1])
                self._breakpoints.update(utc(t) for t, _ in part.samples)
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
            "effective_model_options": self.model_options,
            "warnings": metadata.orbit_warnings,
            "driver_sampling": "prepared model-facing values sampled on request UTC; "
            "no repeated lag or averaging",
            "native_validation": "existing point references only; "
            "along-track native V06 remains pending",
        }
        probe = min(timedelta(microseconds=123456), (window[1] - window[0]) / 2)
        for stamp in (window[0], window[0] + probe, window[1]):
            self._prepare(stamp, 0, 0, sum(self.altitude_range_m) / 2)

    def _prepare(
        self, stamp: datetime, latitude: float, longitude: float, altitude_m: float
    ) -> tuple[SimulationRequest, "PreparedModel"]:
        request = SimulationRequest(
            model=self.metadata.model_id,
            time=stamp,
            altitude_km=altitude_m / 1000,
            latitude=latitude,
            longitude=longitude,
            driver_mode="manual",
            synchronize=False,
            model_options=self.model_options,
        )
        manual = {}
        driver_key: list[object] = []
        for name in self.fields:
            spec = self._requirements[name]
            values = [sampler.at(stamp) for sampler in self._samplers[name]]
            tags = spec.time_tags(request.time_utc.item())
            driver_key.append((name, tuple(values), tags))
            manual[name] = ManualValue(
                values[0] if spec.width == 1 else values,
                spec.unit,
                tags if spec.tag_count > 1 else tags[0],
                self._sources[name],
            )
        # Forecast permission follows the explicit research-mode selection, never a fallback.
        if self.config.scenario == "forecast":
            from dataclasses import replace

            request = replace(
                request, quality_policy=replace(request.quality_policy, allow_predicted=True)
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
            drivers = self.models.resolve_drivers(
                request, self.metadata, manual, resolver=self.resolver
            )
            self._last_driver_key, self._last_drivers = key, drivers
        report = self.models.validate_resolved(self.adapter, request, drivers)
        prepared = PreparedModel(self.adapter, drivers, report)
        return request, prepared

    def sample(
        self, epoch: datetime, latitude_deg: float, longitude_deg: float, altitude_m: float
    ) -> AtmosphereSample:
        if not self.config.valid_start <= epoch <= self.config.valid_end:
            raise ValueError(f"environment: no frozen coverage at {epoch.isoformat()}")
        request, prepared = self._prepare(epoch, latitude_deg, longitude_deg, altitude_m)
        field = prepared.adapter.calculate(request, prepared.drivers)
        if field.request is not request or field.model_version != self.metadata.model_version:
            raise ValueError("environment: adapter returned inconsistent request or version")
        density = float(np.asarray(field.density_kg_m3))
        if not np.isfinite(density) or density <= 0:
            raise ValueError(f"environment: invalid model density at {epoch.isoformat()}")
        traces = {}
        for trace in prepared.drivers.provenance:
            flags = {flag for source in trace.sources for flag in source.quality_conditions()}
            traces[trace.parameter] = {
                "value": prepared.drivers.values[trace.parameter].tolist(),
                "unit": trace.unit,
                "time_tags": [str(t) for t in np.asarray(trace.time_tags).ravel()],
                "quality": sorted(flags),
                "source_ref": f"environment_snapshot.json:{trace.parameter}",
            }
        if "model_time" in field.calculation_metadata:
            traces["_model_evaluation"] = field.calculation_metadata["model_time"]
        return AtmosphereSample(density, json.dumps(traces, sort_keys=True))

    def breakpoints(self, start: datetime, end: datetime) -> tuple[datetime, ...]:
        return tuple(sorted(t for t in self._breakpoints if start < t < end))


def prepare_environment(
    models: "ModelService", config: EnvironmentConfig, window: tuple[datetime, datetime]
) -> PreparedEnvironment:
    if config.kind == "constant":
        assert config.density_kg_m3 is not None
        return ConstantEnvironment(config.density_kg_m3, config.source)
    return PreparedModelEnvironment(models, config, window)
