"""Author's 67-column noDaily encoding, independent of TensorFlow.

Window vectors: current, 0–3, 3–6, 6–9, 9–12, 12–33, 33–57 h.
The daily column consumed and discarded by the research helper is omitted here.
"""

from datetime import datetime, timedelta

import numpy as np
from numpy.typing import NDArray

from thermodensity.core.schemas import SimulationRequest
from thermodensity.models.base import ResolvedDrivers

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


def encode(request: SimulationRequest, drivers: ResolvedDrivers) -> NDArray[np.float32]:
    for name, value in drivers.values.items():
        values = np.asarray(value)
        shape = request.shape + ((7,) if name in HISTORY_NAMES else ())
        if values.shape != shape or not np.all(np.isfinite(values)):
            raise ValueError(f"Invalid TMD {name} shape or nonfinite values")
        if name in {"f107", "f107a", "ae", "sw_n", "sw_t"} and np.any(values <= 0):
            raise ValueError(f"TMD {name} must be positive for log10")
    times = request.time_utc.ravel().tolist()
    ut = np.array([t.hour + t.minute / 60 + (t.second + t.microsecond / 1e6) / 3600 for t in times])
    doy = np.array([t.timetuple().tm_yday for t in times])
    columns: list[NDArray[np.float64]] = []
    for values, period in (
        (ut, 24),
        (doy, 365.25),
        (request.longitude_deg.ravel(), 360),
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
