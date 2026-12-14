"""Author's 67-column noDaily encoding, independent of TensorFlow.

Window vectors: current, 0–3, 3–6, 6–9, 9–12, 12–33, 33–57 h.
The daily column consumed and discarded by the research helper is omitted here.
"""

from datetime import datetime, timedelta

import numpy as np
from numpy.typing import NDArray

from thermodensity.core.schemas import SimulationRequest
from thermodensity.models.base import ModelDrivers

HISTORY_NAMES = ("symh", "ae", "bx", "by", "bz", "sw_n", "sw_v", "sw_t")
WINDOW_HOURS = ((0, 3), (3, 6), (6, 9), (9, 12), (12, 33), (33, 57))


def history_tags(time: datetime, *, delayed: bool = False) -> tuple[datetime, ...]:
    """Current endpoint, followed by all six [start, stop) endpoint pairs."""
    end = time - timedelta(minutes=8 if delayed else 0)
    return (
        end,
        *(
            tag
            for a, b in WINDOW_HOURS
            for tag in (end - timedelta(hours=b), end - timedelta(hours=a))
        ),
    )


def solar_tags(time: datetime) -> tuple[datetime, ...]:
    return (time.replace(hour=0, minute=0, second=0, microsecond=0),)


def encode(request: SimulationRequest, drivers: ModelDrivers) -> NDArray[np.float32]:
    for name, value in drivers.values.items():
        values = np.asarray(value)
        shape = request.shape + ((7,) if name in HISTORY_NAMES else ())
        if values.shape != shape or not np.all(np.isfinite(values)):
            raise ValueError(f"Invalid TMD {name} shape or nonfinite values")
        if name == "sw_v" and np.any(values <= 0):
            raise ValueError("TMD sw_v must be positive in every window")
        if name in {"f107", "f107a", "ae", "sw_n", "sw_t"} and np.any(values <= 0):
            raise ValueError(f"TMD {name} must be positive for log10")
    times = request.time_utc.ravel().tolist()
    ut = np.array([t.hour + t.minute / 60 + (t.second + t.microsecond / 1e6) / 3600 for t in times])
    doy = np.array([t.timetuple().tm_yday for t in times])
    columns: list[NDArray[np.float64]] = []
    for values, period in (
        (ut, 24),
        (doy, 365.25),
        # Longitude is undefined at a geographic pole. Keep the supplied axis
        # for reporting and only canonicalize the network's exact pole features.
        (
            np.where(
                np.abs(request.latitude_deg.ravel()) == 90, 0.0, request.longitude_deg.ravel()
            ),
            360,
        ),
        (request.latitude_deg.ravel(), 360),
    ):
        angle = (values / period) * 2 * np.pi
        columns.extend((np.sin(angle), np.cos(angle)))
    v = drivers.values
    columns.extend(
        (
            (request.altitude_km.ravel() - 250) / 300,
            np.log10(v["f107"].ravel()) / 3,
            np.log10(v["f107a"].ravel()) / 3,
        )
    )
    histories = [v[name].reshape(-1, 7) for name in HISTORY_NAMES]
    symh, ae, bx, by, bz, n, speed, temp = histories
    result = np.column_stack(
        (
            *columns,
            symh / 500,
            np.log10(ae) / 5,
            bx / 60,
            by / 60,
            bz / 60,
            np.log10(n) / 2,
            (speed - 200) / 900,
            (np.log10(temp) - 3) / 4,
        )
    )
    if result.shape != (request.time_utc.size, 67) or not np.all(np.isfinite(result)):
        raise ValueError("TMD features require 67 finite columns and positive logarithm inputs")
    return result.astype(np.float32)


MINUTE = timedelta(minutes=1)


def history_windows(
    time: datetime, *, delayed: bool = False
) -> tuple[tuple[datetime, datetime], ...]:
    """Exact UTC half-open windows on minute labels, including one current sample.

    The author uses (end−1min, end] for current and [start,end) for means.
    Represent current as [floor(end), floor(end)+1min); do not add the old
    floating-DOY 0.1-minute tolerance, which could include a future sample.
    """
    end = history_tags(time, delayed=delayed)[0]
    current = end.replace(second=0, microsecond=0)
    return (
        (current, current + MINUTE),
        *((end - timedelta(hours=b), end - timedelta(hours=a)) for a, b in WINDOW_HOURS),
    )


def minute_window_tags(start: datetime, stop: datetime) -> tuple[datetime, ...]:
    """Minute labels in [start,stop), using exact datetime arithmetic."""
    first = start.replace(second=0, microsecond=0)
    if first < start:
        first += MINUTE
    last = stop.replace(second=0, microsecond=0)
    if last < stop:
        last += MINUTE
    return tuple(first + i * MINUTE for i in range((last - first) // MINUTE))


def history_means(
    values: dict[datetime, float], times: tuple[datetime, ...], *, delayed: bool = False
) -> dict[datetime, tuple[float, ...]]:
    """Prefix sums over already verified complete minutes; normalize only afterwards."""
    from thermodensity.data.types import EPOCH

    ordered = sorted(values)
    ticks = np.array([(t - EPOCH) // timedelta(microseconds=1) for t in ordered], dtype=np.int64)
    prefix = np.concatenate(([0.0], np.cumsum([values[t] for t in ordered], dtype=np.float64)))
    output = {}
    for time in times:
        means = []
        for start, stop in history_windows(time, delayed=delayed):
            count = (stop - start) // MINUTE
            left = np.searchsorted(ticks, (start - EPOCH) // timedelta(microseconds=1))
            right = np.searchsorted(ticks, (stop - EPOCH) // timedelta(microseconds=1))
            if count <= 0 or right - left != count:
                raise ValueError(
                    f"Incomplete TMD minute window [{start.isoformat()}, {stop.isoformat()})"
                )
            means.append(float((prefix[right] - prefix[left]) / count))
        output[time] = tuple(means)
    return output
