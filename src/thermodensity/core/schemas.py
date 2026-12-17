"""Broadcast sampling coordinates and model outputs in canonical units."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from functools import lru_cache
from types import MappingProxyType
from typing import Any, TypeAlias

import numpy as np
from numpy.typing import ArrayLike, NDArray

from thermodensity.data.types import as_utc, parse_utc

DENSITY_UNIT = "kg m-3"

TimeArray: TypeAlias = NDArray[np.object_]
FloatArray: TypeAlias = NDArray[np.float64]
Output: TypeAlias = float | FloatArray


class DriverMode(StrEnum):
    AUTOMATIC = "automatic"
    DATABASE = "database"
    MANUAL = "manual"


class DriverInterpolation(StrEnum):
    """How a driver's native time resolution is mapped onto the request times.

    STEP holds each published sample until the next one, which is how the
    indices are defined (daily values, 3 h bins). LINEAR interpolates between
    the two neighbouring samples instead, so a 6 min series has no level jump
    at a bin boundary. It is a modelling choice and must stay explicit.
    """

    STEP = "step"
    MINUTE_LINEAR = "minute_linear"  # TMD minute histories only, solar inputs held by day
    LINEAR = "linear"


class ProvenanceStatus(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class QualityPolicy:
    allow_provisional: bool = True
    allow_unknown: bool = True
    allow_interpolated: bool = False
    allow_predicted: bool = False
    allow_stale: bool = False


@dataclass(frozen=True)
class SourceRecord:
    data_source: str
    product_id: str
    source_url: str | None = None
    source_file: str | None = None
    source_version: str | None = None
    file_hash: str | None = None
    quality_flags: tuple[str, ...] = ("unknown",)
    interpolation_status: str = "unknown"
    prediction_status: str = "unknown"
    source_time_tags: tuple[datetime, ...] = ()
    observation_revision_ids: tuple[int, ...] = ()
    refresh_status: str = "not_checked"
    refresh_error: str | None = None
    affected_time_windows: tuple[str, ...] = ()
    last_success_at_utc: datetime | None = None

    def quality_conditions(self) -> frozenset[str]:
        """Return one quality interpretation or reject contradictory evidence."""
        conditions = set(self.quality_flags)
        if self.prediction_status == "predicted":
            if "not_predicted" in conditions:
                raise ValueError("prediction status conflicts with quality flags")
            conditions.add("predicted")
        elif self.prediction_status == "not_predicted" and "predicted" in conditions:
            raise ValueError("prediction status conflicts with quality flags")
        if self.interpolation_status == "filled":
            if "not_interpolated" in conditions:
                raise ValueError("interpolation status conflicts with quality flags")
            conditions.add("interpolated")
        elif self.interpolation_status == "none" and "interpolated" in conditions:
            raise ValueError("interpolation status conflicts with quality flags")
        return frozenset(conditions)


@dataclass(frozen=True)
class ManualCSVSource(SourceRecord):
    """The optional declaration belongs to a use of the bytes, not the file hash."""

    filename: str = ""
    scenario: str | None = None
    issued_at: str | None = None
    valid_start: str | None = None
    valid_end: str | None = None

    def reference(self) -> dict[str, str | None]:
        return {
            "format": "csv-v1",
            **({"sampling": "linear"} if self.interpolation_status == "time_linear" else {}),
            "path": self.source_file,
            "sha256": self.file_hash,
            "filename": self.filename,
            "scenario": self.scenario,
            "source": self.source_version,
            "issued_at": self.issued_at,
            "valid_start": self.valid_start,
            "valid_end": self.valid_end,
        }


@dataclass(frozen=True)
class DriverProvenance:
    parameter: str
    unit: str
    time_tags: TimeArray
    sources: tuple[SourceRecord, ...]
    method: str | None = None

    @property
    def data_source(self) -> str:
        return self.sources[0].data_source

    @property
    def source_version(self) -> str | None:
        return self.sources[0].source_version


@dataclass(frozen=True)
class SpatialDriverSummary:
    """Per-time component limits and the median over all original inputs."""

    positions: int
    minimum: FloatArray
    maximum: FloatArray
    window_median: float


@dataclass(frozen=True)
class DriverTrace:
    """Display trace derived from the resolved model inputs.

    ``times`` carries one UTC entry per request sample; ``values`` keeps the
    model-facing width, so a vector driver such as the NRLMSIS 3 h ap history
    has shape ``(samples, width)``. When a section varies with position,
    ``values`` contains per-time spatial medians, ``spatial`` describes their
    ranges, and the original arrays remain in the run's input records.
    """

    model: str
    parameter: str
    unit: str
    times: TimeArray
    values: FloatArray
    spatial: SpatialDriverSummary | None = None


def utc_array(value: Any) -> TimeArray:
    """Parse timezone-aware inputs. NumPy datetime64 represents UTC by contract."""
    if isinstance(value, list):
        # JSON section histories repeat the same ISO tags at every position.
        # Keep string references instead of building a fixed-width Unicode array.
        tags = np.asarray(value, dtype=object)
        if tags.size and all(type(tag) is str for tag in tags.flat):
            parse = lru_cache(maxsize=128)(parse_utc)
            return np.fromiter(map(parse, tags.flat), dtype=np.object_, count=tags.size).reshape(
                tags.shape
            )

    items = np.asarray(value)
    output = np.empty(items.shape, dtype=object)
    for index in np.ndindex(items.shape):
        item = items[index]
        if isinstance(item, np.datetime64):
            if np.isnat(item):
                raise ValueError("NaT is not a UTC timestamp")
            converted = item.astype("datetime64[us]")
            if converted != item:
                raise ValueError("UTC timestamps require microsecond precision or coarser")
            stamp = converted.item()
            if not isinstance(stamp, datetime):
                raise ValueError("UTC timestamp is outside the Python datetime range")
            output[index] = stamp.replace(tzinfo=UTC)
        elif isinstance(item, datetime):
            output[index] = as_utc(item)
        elif isinstance(item, str):
            output[index] = parse_utc(item)
        else:
            raise ValueError(f"Invalid UTC timestamp: {item!r}")
    return output


@dataclass(frozen=True, init=False)
class SimulationRequest:
    """Each broadcast element denotes one sample at WGS84 geodetic coordinates."""

    model: str
    time_utc: TimeArray
    altitude_km: FloatArray
    latitude_deg: FloatArray
    longitude_deg: FloatArray
    driver_mode: DriverMode
    quality_policy: QualityPolicy
    driver_interpolation: DriverInterpolation
    synchronize: bool
    chunk_size: int
    model_options: Mapping[str, str]

    def __init__(
        self,
        *,
        model: str,
        time: Any,
        altitude_km: ArrayLike,
        latitude: ArrayLike,
        longitude: ArrayLike,
        driver_mode: DriverMode | str = DriverMode.AUTOMATIC,
        quality_policy: QualityPolicy | None = None,
        driver_interpolation: DriverInterpolation | str = DriverInterpolation.STEP,
        synchronize: bool = True,
        chunk_size: int = 16384,
        model_options: Mapping[str, str] | None = None,
    ) -> None:
        if not model or isinstance(chunk_size, bool) or not isinstance(chunk_size, int):
            raise ValueError("A model ID and a positive integer chunk_size are required")
        if chunk_size <= 0:
            raise ValueError("chunk_size must be positive")
        inputs = (
            utc_array(time),
            np.asarray(altitude_km, dtype=np.float64),
            np.asarray(latitude, dtype=np.float64),
            np.asarray(longitude, dtype=np.float64),
        )
        arrays = np.broadcast_arrays(*inputs)
        if arrays[0].size == 0:
            raise ValueError("Simulation sampling cannot be empty")
        for name, values, minimum, maximum in (
            ("altitude", arrays[1], -np.inf, np.inf),
            ("latitude", arrays[2], -90, 90),
            ("longitude", arrays[3], -180, 180),
        ):
            if not np.all(np.isfinite(values) & (values >= minimum) & (values <= maximum)):
                raise ValueError(f"Invalid {name} coordinates")
        for name, values in zip(
            ("time_utc", "altitude_km", "latitude_deg", "longitude_deg"), arrays, strict=True
        ):
            copy = values.copy()
            copy.setflags(write=False)
            object.__setattr__(self, name, copy)
        object.__setattr__(self, "model", model)
        object.__setattr__(self, "driver_mode", DriverMode(driver_mode))
        object.__setattr__(self, "quality_policy", quality_policy or QualityPolicy())
        object.__setattr__(self, "driver_interpolation", DriverInterpolation(driver_interpolation))
        object.__setattr__(self, "synchronize", synchronize)
        object.__setattr__(self, "chunk_size", chunk_size)
        object.__setattr__(self, "model_options", MappingProxyType(dict(model_options or {})))

    @property
    def shape(self) -> tuple[int, ...]:
        return self.time_utc.shape


@dataclass(frozen=True)
class DensityField:
    request: SimulationRequest
    model_version: str
    density_kg_m3: Output
    temperature_k: Output | None = None
    species_number_density: Mapping[str, Output] = field(default_factory=dict)
    exospheric_temperature_k: Output | None = None
    driver_metadata: tuple[DriverProvenance, ...] = ()
    provenance_status: ProvenanceStatus = ProvenanceStatus.UNKNOWN
    calculation_metadata: Mapping[str, Any] = field(default_factory=dict)
    run_id: str | None = None
    density_std_kg_m3: Output | None = None

    def __post_init__(self) -> None:
        def output(value: Output, name: str, *, species: bool = False) -> Output:
            values = np.asarray(value, dtype=np.float64)
            if values.shape != self.request.shape:
                raise ValueError(f"{name} shape {values.shape} differs from {self.request.shape}")
            if species:
                good = (np.isfinite(values) & (values >= 0)) | np.isnan(values)
            else:
                good = np.isfinite(values) & (values > 0)
            if not np.all(good):
                raise ValueError(f"Invalid {name} from {self.model_id}")
            return float(values.item()) if not values.ndim else values

        object.__setattr__(self, "density_kg_m3", output(self.density_kg_m3, "density"))
        if self.temperature_k is not None:
            object.__setattr__(self, "temperature_k", output(self.temperature_k, "temperature"))
        if self.exospheric_temperature_k is not None:
            object.__setattr__(
                self,
                "exospheric_temperature_k",
                output(self.exospheric_temperature_k, "exospheric temperature"),
            )
        if self.density_std_kg_m3 is not None:
            std = np.asarray(self.density_std_kg_m3, dtype=np.float64)
            if std.shape != self.request.shape or not np.all(np.isfinite(std) & (std >= 0)):
                raise ValueError("Invalid density standard deviation shape or values")
            object.__setattr__(
                self, "density_std_kg_m3", float(std.item()) if not std.ndim else std
            )
        species = {
            name: output(values, name, species=True)
            for name, values in self.species_number_density.items()
        }
        object.__setattr__(self, "species_number_density", MappingProxyType(species))

    @property
    def density_unit(self) -> str:
        return DENSITY_UNIT

    @property
    def time_utc(self) -> TimeArray:
        return self.request.time_utc

    @property
    def altitude_km(self) -> FloatArray:
        return self.request.altitude_km

    @property
    def latitude_deg(self) -> FloatArray:
        return self.request.latitude_deg

    @property
    def longitude_deg(self) -> FloatArray:
        return self.request.longitude_deg

    @property
    def model_id(self) -> str:
        return self.request.model

    @property
    def driver_mode(self) -> DriverMode:
        return self.request.driver_mode
