"""JSON payload helpers for the perturbation panel's driver curves."""

from collections.abc import Sequence
from datetime import datetime

import numpy as np

from thermodensity.core.schemas import DriverTrace

#: 单个参数一条曲线最多返回的点数；超出时按等步长抽稀并在面板上注明。
MAX_CURVE_POINTS = 1500


def epoch_ms(stamp: datetime) -> int:
    return int(stamp.timestamp() * 1000)


def compress_curve(
    times: Sequence[datetime], values: Sequence[float]
) -> tuple[list[datetime], list[float]]:
    """Keep both ends of every constant run so step drivers stay exact.

    Daily F10.7 or 3 h ap hold one value until the next published sample. Sending
    every request instant would repeat the same number thousands of times; keeping
    the first and last index of each plateau preserves the staircase exactly.
    """
    count = len(times)
    if count <= 2:
        return list(times), list(values)
    keep = [0]
    for index in range(1, count - 1):
        if values[index] != values[index - 1] or values[index] != values[index + 1]:
            keep.append(index)
    keep.append(count - 1)
    return [times[index] for index in keep], [values[index] for index in keep]


def decimate(
    times: Sequence[datetime], values: Sequence[float], limit: int
) -> tuple[list[datetime], list[float], bool]:
    """Evenly subsample an over-long curve, always keeping the last sample."""
    if len(times) <= limit:
        return list(times), list(values), False
    step = max(1, int(np.ceil(len(times) / limit)))
    indices = list(range(0, len(times), step))
    if indices[-1] != len(times) - 1:
        indices.append(len(times) - 1)
    return [times[index] for index in indices], [values[index] for index in indices], True


def curve_payload(trace: DriverTrace, *, limit: int = MAX_CURVE_POINTS) -> dict[str, object]:
    """One parameter of one model, reduced for the browser."""
    values = np.asarray(trace.values, dtype=np.float64)
    components = 1 if values.ndim == 1 else int(values.shape[1])
    curve = values if values.ndim == 1 else values[:, 0]
    times, points = compress_curve(list(trace.times), curve.tolist())
    times, points, truncated = decimate(times, points, limit)
    return {
        "name": trace.parameter,
        "unit": trace.unit,
        "components": components,
        "times": [epoch_ms(stamp) for stamp in times],
        "values": points,
        "truncated": truncated,
    }
