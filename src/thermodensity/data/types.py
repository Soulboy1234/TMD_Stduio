"""Time windows, source products and normalized observations."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_PRODUCT_COMPONENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
# Calendar dates, extended or compact clocks, and UTC or an explicit offset.
# datetime.fromisoformat alone accepts arbitrary separators and truncates fractions.
_TIMESTAMP = re.compile(
    r"(?:[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{8})[Tt ][0-9]{2}"
    r"(?:(:?)[0-9]{2}(?:\1[0-9]{2}(?:[.,](?P<fraction>[0-9]+))?)?)?"
    r"(?:Z|[+-][0-9]{2}(?::?[0-5][0-9])?)?"
)


class MissingTimezoneError(ValueError):
    """A valid timestamp has no UTC offset."""


def as_utc(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise MissingTimezoneError("A timezone-aware timestamp is required")
    try:
        return value.astimezone(UTC)
    except OverflowError as error:
        raise ValueError("UTC timestamp is outside the supported date range") from error


def parse_utc(value: str) -> datetime:
    match = _TIMESTAMP.fullmatch(value)
    if not match:
        raise ValueError("Invalid UTC timestamp. Use a timezone-aware ISO 8601 date and time")
    fraction = match.group("fraction") or ""
    if fraction[6:].strip("0"):
        raise ValueError("UTC timestamps require microsecond precision or coarser")
    return as_utc(datetime.fromisoformat(value))


@dataclass(frozen=True, order=True)
class TimeWindow:
    """Half-open UTC interval [start, end)."""

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "start", as_utc(self.start))
        object.__setattr__(self, "end", as_utc(self.end))
        if self.start >= self.end:
            raise ValueError("The start must precede the end")

    def contains(self, timestamp: datetime) -> bool:
        return self.start <= timestamp < self.end

    def aligned(self, cadence_seconds: int) -> "TimeWindow | None":
        if cadence_seconds <= 0:
            raise ValueError("Cadence must be positive")
        step = timedelta(seconds=cadence_seconds)

        def ceil(timestamp: datetime) -> datetime:
            quotient, remainder = divmod(timestamp - EPOCH, step)
            return EPOCH + (quotient + bool(remainder)) * step

        start, end = ceil(self.start), ceil(self.end)
        return TimeWindow(start, end) if start < end else None


class Quality(StrEnum):
    VALID = "valid"
    MISSING = "missing"
    FILL_VALUE = "fill_value"
    SUSPECT = "suspect"
    INTERPOLATED = "interpolated"
    DERIVED = "derived"


class ProcessingLevel(StrEnum):
    UNKNOWN = "unknown"
    QUICKLOOK = "quicklook"
    PROVISIONAL = "provisional"
    DEFINITIVE = "definitive"

    @property
    def priority(self) -> int:
        return _LEVEL_PRIORITY[self]


_LEVEL_PRIORITY = {
    ProcessingLevel.UNKNOWN: 0,
    ProcessingLevel.QUICKLOOK: 1,
    ProcessingLevel.PROVISIONAL: 2,
    ProcessingLevel.DEFINITIVE: 3,
}


@dataclass(frozen=True)
class Field:
    name: str
    unit: str
    coordinate_system: str | None = None


OMNI_PHYSICAL_FIELDS = (
    Field("bx_gse", "nT", "GSE"),
    Field("by_gse", "nT", "GSE"),
    Field("bz_gse", "nT", "GSE"),
    Field("bx_gsm", "nT", "GSM"),
    Field("by_gsm", "nT", "GSM"),
    Field("bz_gsm", "nT", "GSM"),
    Field("sw_speed", "km/s"),
    Field("vx_gse", "km/s", "GSE"),
    Field("vy_gse", "km/s", "GSE"),
    Field("vz_gse", "km/s", "GSE"),
    Field("proton_density", "cm-3"),
    Field("proton_temperature", "K"),
    Field("flow_pressure", "nPa"),
)
INDEX_FIELDS = (
    Field("Dst", "nT"),
    Field("AE", "nT"),
    Field("SYM-H", "nT"),
    Field("Kp", "index"),
    Field("ap", "index"),
    Field("Ap", "index"),
    Field("F10.7", "sfu"),
    Field("S10.7", "sfu"),
    Field("M10.7", "sfu"),
    Field("Y10.7", "sfu"),
    Field("F10.7_81d", "sfu"),
    Field("S10.7_81d", "sfu"),
    Field("M10.7_81d", "sfu"),
    Field("Y10.7_81d", "sfu"),
    Field("dTc", "K"),
)
FIELDS = {field.name: field for field in (*OMNI_PHYSICAL_FIELDS, *INDEX_FIELDS)}


@dataclass(frozen=True)
class Product:
    source: str
    product_id: str
    cadence_seconds: int
    parameters: tuple[str, ...]
    max_request: timedelta
    monthly_archive: bool = False

    def __post_init__(self) -> None:
        if (
            not _PRODUCT_COMPONENT.fullmatch(self.source)
            or not _PRODUCT_COMPONENT.fullmatch(self.product_id)
            or self.cadence_seconds <= 0
            or self.max_request < self.step
            or self.max_request % self.step
            or not self.parameters
            or len(set(self.parameters)) != len(self.parameters)
            or not set(self.parameters).issubset(FIELDS)
        ):
            raise ValueError("Invalid product cadence, request limit or parameters")

    @property
    def step(self) -> timedelta:
        return timedelta(seconds=self.cadence_seconds)


@dataclass(frozen=True)
class Observation:
    time_utc: datetime
    parameter: str
    value: float | None
    raw_value: str | None
    raw_unit: str
    conversion: str
    quality_flag: Quality
    processing_level: ProcessingLevel = ProcessingLevel.UNKNOWN
    version_code: str | None = None
    raw_time: str | None = None
    source_flag: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "time_utc", as_utc(self.time_utc))
