"""Normalize source values while retaining original tokens and processing status."""

from collections.abc import Callable, Sequence
from datetime import datetime
from decimal import Decimal, InvalidOperation
from math import isfinite

from thermodensity.core.exceptions import DataFormatError
from thermodensity.data.types import Observation, ProcessingLevel, Quality

_NONNEGATIVE = {
    "sw_speed",
    "proton_density",
    "proton_temperature",
    "flow_pressure",
    "F10.7",
    "S10.7",
    "M10.7",
    "Y10.7",
    "F10.7_81d",
    "S10.7_81d",
    "M10.7_81d",
    "Y10.7_81d",
}
_MAX_VALUE = {"Kp": 9, "ap": 400, "Ap": 400}


def normalize(
    time: datetime,
    parameter: str,
    raw: str | None,
    raw_unit: str,
    *,
    fill: Sequence[Decimal] = (),
    conversion: str = "identity",
    transform: Callable[[float], float] = float,
    level: ProcessingLevel = ProcessingLevel.UNKNOWN,
    version: str | None = None,
    raw_time: str | None = None,
    source_flag: str | None = None,
) -> Observation:
    value = None
    if raw is None or not raw.strip():
        quality = Quality.MISSING
    else:
        try:
            number = Decimal(raw)
        except InvalidOperation as error:
            raise DataFormatError(
                f"Invalid {parameter} value at {raw_time or time}: {raw!r}"
            ) from error
        if not number.is_finite():
            quality = Quality.MISSING if number.is_nan() else Quality.SUSPECT
        elif number in fill:
            quality = Quality.FILL_VALUE
        else:
            converted = transform(float(number))
            if (
                not isfinite(converted)
                or (parameter in _NONNEGATIVE and converted < 0)
                or (parameter in _MAX_VALUE and not 0 <= converted <= _MAX_VALUE[parameter])
            ):
                quality = Quality.SUSPECT
            else:
                value, quality = converted, Quality.VALID
    return Observation(
        time,
        parameter,
        value,
        raw,
        raw_unit,
        conversion,
        quality,
        level,
        version,
        raw_time,
        source_flag,
    )
