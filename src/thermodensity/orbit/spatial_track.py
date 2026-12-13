"""Display-only ITRS polylines from original common samples, without interpolation."""

from threading import Event
from typing import Any

import numpy as np

from thermodensity.core.exceptions import SimulationCancelled


def spatial_track(
    positions: Any, times: Any, max_gap_s: float | None, cancelled: Event
) -> dict[str, Any]:
    points, axis = np.asarray(positions, dtype=float), np.asarray(times, dtype=float)
    if points.shape != (len(axis), 3):
        raise ValueError("spatial track: require aligned ITRS xyz and time samples")
    valid = np.all(np.isfinite(points), axis=1) & np.isfinite(axis)
    breaks = ~valid
    if len(axis) > 1:
        gaps = np.diff(axis)
        breaks[1:] |= ~valid[:-1] | (gaps <= 0)
        if max_gap_s is not None:
            breaks[1:] |= gaps > max_gap_s + 1e-6
    segments, first = [], 0
    tolerance_m = 10.0
    for last in np.r_[np.flatnonzero(breaks), len(axis)]:
        if cancelled.is_set():
            raise SimulationCancelled("轨道演化比较已取消")
        if last > first:
            # Bound work on long, repeatedly looping orbits; neighbouring chunks
            # share an original endpoint and remain one continuous display segment.
            edges = list(range(first, int(last) - 1, 4096)) + [int(last) - 1]
            keep = set(edges)
            stack = list(zip(edges[:-1], edges[1:], strict=True))
            while stack:
                if cancelled.is_set():
                    raise SimulationCancelled("轨道演化比较已取消")
                start, end = stack.pop()
                if end <= start + 1:
                    continue
                a, b = points[start], points[end]
                direction = b - a
                square = float(direction @ direction)
                inside = points[start + 1 : end]
                # Row-wise dot products avoid spurious BLAS matmul warnings on macOS.
                dots = np.einsum("ij,j->i", inside - a, direction)
                fractions = np.clip(dots / square, 0, 1) if square else 0
                errors = np.linalg.norm(
                    inside - (a + np.asarray(fractions)[..., None] * direction), axis=1
                )
                at = int(np.argmax(errors))
                if errors[at] > tolerance_m:
                    index = start + 1 + at
                    keep.add(index)
                    stack.extend(((start, index), (index, end)))
            segments.append(sorted(keep))
        first = int(last) if last < len(axis) and valid[last] else int(last) + 1
    vertices: list[list[float]] = []
    for indices in segments:
        if vertices:
            vertices.append([np.nan] * 3)
        vertices.extend(points[indices].tolist())
    return {
        "position_itrs_m": np.asarray(vertices, dtype=float).reshape(-1, 3),
        "source_count": len(axis),
        "tolerance_m": tolerance_m,
        "frame": "ITRS / WGS84",
        "sampling": "完整共同 UTC 原始节点按三维弦距简化（最大 10 m）；"
        "缺测及稀疏采样断线；不生成新轨道点；仅用于显示",
    }
