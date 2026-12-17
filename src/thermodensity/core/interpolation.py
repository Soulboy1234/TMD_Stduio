"""Shared sampling of integer-valued drivers on a UTC timeline."""

from datetime import timedelta

_MICROSECOND = timedelta(microseconds=1)


def interpolate_integer(left: int, right: int, elapsed: timedelta, interval: timedelta) -> int:
    """Round an exact linear blend to the nearest integer, ties toward +infinity.

    The endpoints are validated before sampling. Never form a floating-point
    time fraction: e.g. 45 K at 42/60 of an hour falls just below 31.5 in binary.
    """
    duration = interval // _MICROSECOND
    offset = elapsed // _MICROSECOND
    return (left * (duration - offset) + right * offset + duration // 2) // duration


def linear_value(
    left: float, right: float, elapsed: timedelta, interval: timedelta, *, integer: bool
) -> float:
    """Blend validated nodes in native units, with exact integer-K rounding for dTc."""
    if integer:
        return interpolate_integer(int(left), int(right), elapsed, interval)
    return left + (right - left) * (elapsed / interval)
