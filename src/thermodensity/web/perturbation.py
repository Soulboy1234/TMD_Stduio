"""JSON payload helpers for the perturbation panel's driver curves."""

from collections.abc import Sequence
from datetime import datetime

import numpy as np

from thermodensity.core.schemas import DriverTrace

#: 单个参数一条曲线最多返回的点数；超出时按等步长抽稀并在面板上注明。
MAX_CURVE_POINTS = 1500


def epoch_ms(stamp: datetime) -> int:
    return int(stamp.timestamp() * 1000)


def _compress_indices(times: Sequence[datetime], values: Sequence[Sequence[float]]) -> list[int]:
    """Indices that keep both ends of every constant run across all components."""
    count = len(times)
    if count <= 2:
        return list(range(count))
    keep = [0]
    for index in range(1, count - 1):
        before, here, after = values[index - 1], values[index], values[index + 1]
        if any(
            here[part] != before[part] or here[part] != after[part] for part in range(len(here))
        ):
            keep.append(index)
    keep.append(count - 1)
    return keep


def compress_curve(
    times: Sequence[datetime], values: Sequence[float]
) -> tuple[list[datetime], list[float]]:
    """Keep both ends of every constant run so step drivers stay exact.

    Daily F10.7 or 3 h ap hold one value until the next published sample. Sending
    every request instant would repeat the same number thousands of times; keeping
    the first and last index of each plateau preserves the staircase exactly.
    """
    keep = _compress_indices(times, [[value] for value in values])
    return [times[index] for index in keep], [values[index] for index in keep]


def _decimate_indices(count: int, limit: int) -> tuple[list[int], bool]:
    if count <= limit:
        return list(range(count)), False
    step = max(1, int(np.ceil(count / limit)))
    indices = list(range(0, count, step))
    if indices[-1] != count - 1:
        indices.append(count - 1)
    return indices, True


def decimate(
    times: Sequence[datetime], values: Sequence[float], limit: int
) -> tuple[list[datetime], list[float], bool]:
    """Evenly subsample an over-long curve, always keeping the last sample."""
    indices, truncated = _decimate_indices(len(times), limit)
    return [times[index] for index in indices], [values[index] for index in indices], truncated


def curve_payload(trace: DriverTrace, *, limit: int = MAX_CURVE_POINTS) -> dict[str, object]:
    """One parameter of one model, reduced for the browser.

    Vector drivers keep every component so the panel can draw one line per
    component; ``values`` stays the first component for callers that only need a
    single curve.
    """
    values = np.asarray(trace.values, dtype=np.float64)
    if values.ndim == 1:
        values = values.reshape(-1, 1)
    times = list(trace.times)
    # Preserve changes in the spatial range even on a constant median plateau.
    channels = values
    if trace.spatial:
        low = trace.spatial.minimum.reshape(values.shape)
        high = trace.spatial.maximum.reshape(values.shape)
        channels = np.column_stack((values, low, high))
    keep = _compress_indices(times, channels.tolist())
    selected, truncated = _decimate_indices(len(keep), limit)
    indices = [keep[index] for index in selected]
    times = [times[index] for index in indices]
    values = values[indices]
    payload: dict[str, object] = {
        "name": trace.parameter,
        "unit": trace.unit,
        "components": int(values.shape[1]),
        "times": [epoch_ms(stamp) for stamp in times],
        "values": values[:, 0].tolist(),
        "truncated": truncated,
    }
    if values.shape[1] > 1:
        payload["component_values"] = values.T.tolist()
    if trace.spatial:
        payload["spatial"] = {
            "positions": trace.spatial.positions,
            "statistic": "median",
            "minimum": low[indices].T.tolist(),
            "maximum": high[indices].T.tolist(),
            "window_minimum": float(low.min()),
            "window_maximum": float(high.max()),
        }
    return payload
