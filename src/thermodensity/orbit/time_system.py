"""Two-part Julian dates and continuous TAI seconds, with no network access."""

import calendar
import re
import warnings
from dataclasses import dataclass
from datetime import UTC, datetime
from math import isfinite

import erfa


def utc(value: str | datetime) -> datetime:
    """Validate before datetime or Pydantic can truncate or infer Unix time."""
    if not isinstance(value, (str, datetime)):
        raise ValueError("epoch: require ISO 8601 UTC or datetime")
    if isinstance(value, str) and re.search(r"[.,][0-9]{7}", value):
        raise ValueError("UTC: maximum precision is one microsecond (6 fractional digits)")
    try:
        stamp = (
            datetime.fromisoformat(value.replace("Z", "+00:00"))
            if isinstance(value, str)
            else value
        )
    except ValueError as error:
        raise ValueError(
            "epoch: require ISO 8601 UTC; leap-second labels are unsupported"
        ) from error
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("epoch: timezone is required")
    return stamp.astimezone(UTC)


def utc_jd(stamp: datetime) -> tuple[float, float]:
    stamp = utc(stamp)
    with warnings.catch_warnings():
        warnings.simplefilter("error", erfa.ErfaWarning)
        try:
            a, b = erfa.dtf2d(
                "UTC",
                stamp.year,
                stamp.month,
                stamp.day,
                stamp.hour,
                stamp.minute,
                stamp.second + stamp.microsecond / 1e6,
            )
        except erfa.ErfaWarning as error:
            raise ValueError(
                f"epoch: ERFA leap-second table does not cover {stamp}: {error}"
            ) from error
    return float(a), float(b)


@dataclass(frozen=True)
class OrbitClock:
    epoch: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "epoch", utc(self.epoch))
        utc_jd(self.epoch)

    def seconds(self, stamp: datetime) -> float:
        a, b = erfa.utctai(*utc_jd(self.epoch))
        c, d = erfa.utctai(*utc_jd(stamp))
        return float(((c - a) + (d - b)) * 86400)

    def at(self, seconds: float) -> datetime:
        a, b = erfa.utctai(*utc_jd(self.epoch))
        u, v = erfa.taiutc(a, b + seconds / 86400)
        year, month, day, hms = erfa.d2dtf("UTC", 6, u, v)
        h, m, s, fraction = (int(item) for item in hms)
        if s == 60:
            raise ValueError("epoch: Python datetime cannot represent a leap second")
        return datetime(int(year), int(month), int(day), h, m, s, fraction, tzinfo=UTC)

    def validate_window(self, end: datetime) -> float:
        end = utc(end)
        seconds = self.seconds(end)
        if abs(seconds - (end - self.epoch).total_seconds()) > 1e-4:
            raise ValueError(
                "time window crosses a leap second unsupported by model datetime inputs"
            )
        if seconds <= 0:
            raise ValueError("end: must follow epoch")
        return seconds


def duration_end(epoch: datetime, value: float, unit: str) -> datetime:
    epoch = utc(epoch)
    value = float(value)
    if not isfinite(value):
        raise ValueError("duration: require a finite value")
    if unit == "months":
        if not value.is_integer() or value <= 0:
            raise ValueError("duration: calendar months must be positive integers")
        index = epoch.year * 12 + epoch.month - 1 + int(value)
        year, month = divmod(index, 12)
        month += 1
        return epoch.replace(
            year=year, month=month, day=min(epoch.day, calendar.monthrange(year, month)[1])
        )
    factors = {"seconds": 1, "minutes": 60, "hours": 3600, "days": 86400}
    if unit not in factors or value <= 0:
        raise ValueError("duration: invalid value or unit")
    return OrbitClock(epoch).at(value * factors[unit])
