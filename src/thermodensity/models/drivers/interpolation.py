"""Blend drivers published on daily and 3 h boundaries onto arbitrary UTC request times.

``step`` keeps each published sample until the next boundary, which is how the
indices are defined. ``linear`` blends the two samples that bracket the request
time instead, so a 6 min series does not jump at every boundary. The blend is a
modelling choice: callers must record it, never apply it silently.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta

BIN = timedelta(hours=3)
DAY = timedelta(days=1)


def day_fraction(time: datetime) -> float:
    """Fraction of the UTC day elapsed at ``time``; 0 exactly at midnight."""
    start = time.replace(hour=0, minute=0, second=0, microsecond=0)
    return (time - start) / DAY


def bin_fraction(time: datetime) -> float:
    """Fraction of the containing 3 h bin elapsed; 0 exactly at a bin boundary."""
    start = time.replace(hour=time.hour // 3 * 3, minute=0, second=0, microsecond=0)
    return (time - start) / BIN


def blend(lower: float, upper: float, fraction: float) -> float:
    """Value ``fraction`` of the way from the lower to the upper sample."""
    return lower + fraction * (upper - lower)


def blend_each(
    lower: Sequence[float], upper: Sequence[float], fraction: float
) -> tuple[float, ...]:
    """Blend two equally sized samples element by element."""
    if len(lower) != len(upper):
        raise ValueError("Interpolated driver samples must have the same width")
    return tuple(blend(first, second, fraction) for first, second in zip(lower, upper, strict=True))
