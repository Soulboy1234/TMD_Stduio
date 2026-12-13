"""Projection-safe display geometry from original samples, never orbital states."""

from typing import Any

import numpy as np


def _simplify(points: np.ndarray[Any, Any], tolerance: float) -> list[int]:
    keep = {0, len(points) - 1}
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        if last - first < 2:
            continue
        a, b = points[first], points[last]
        direction = b - a
        square = float(direction @ direction)
        interior = points[first + 1 : last]
        # Row-wise dot products avoid spurious BLAS matmul warnings on macOS.
        dots = np.einsum("ij,j->i", interior - a, direction)
        fractions = np.clip(dots / square, 0, 1) if square else 0
        projected = a + np.asarray(fractions)[..., None] * direction
        errors = np.linalg.norm(interior - projected, axis=1)
        index = first + 1 + int(np.argmax(errors))
        # Keep long projected edges subdivided even when locally straight.
        if float(np.max(errors)) <= tolerance:
            if abs(b[0] - a[0]) <= 30 and abs(b[1] - a[1]) <= 15:
                continue
            index = (first + last) // 2
        keep.add(index)
        stack.extend(((first, index), (index, last)))
    return sorted(keep)


def ground_track(
    longitudes: Any,
    latitudes: Any,
    times: Any = None,
    *,
    max_gap_s: float | None = None,
    tolerance_deg: float = 0.1,
) -> dict[str, Any]:
    lon, lat = np.asarray(longitudes, dtype=float), np.asarray(latitudes, dtype=float)
    if lon.ndim != 1 or lon.shape != lat.shape:
        raise ValueError("ground track: require aligned one-dimensional coordinates")
    valid = np.isfinite(lon) & np.isfinite(lat) & (abs(lon) <= 180) & (abs(lat) <= 90)
    breaks = ~valid
    reasons = {"dateline": 0, "polar_projection": 0, "sparse": 0}
    if len(lon) > 1:
        jump = abs(np.diff(lon))
        dateline = jump > 180
        # Longitude is singular at a pole. A straight Plate Carree chord here
        # crosses a region the satellite never traversed; retain a visible gap.
        polar = (jump > 30) & (np.maximum(abs(lat[:-1]), abs(lat[1:])) >= 80) & ~dateline
        sparse = np.zeros(len(jump), dtype=bool)
        if times is not None and max_gap_s is not None:
            axis = np.asarray(times, dtype=float)
            if axis.shape != lon.shape:
                raise ValueError("ground track: UTC axis does not match coordinates")
            gaps = np.diff(axis)
            sparse = ~np.isfinite(gaps) | (gaps <= 0) | (gaps > max_gap_s + 1e-6)
        breaks[1:] |= dateline | polar | sparse | ~valid[:-1]
        reasons = {
            "dateline": int(dateline.sum()),
            "polar_projection": int(polar.sum()),
            "sparse": int(sparse.sum()),
        }
    segments = []
    start = 0
    for end in np.r_[np.flatnonzero(breaks), len(lon)]:
        if end > start:
            segment = np.column_stack((lon[start:end], lat[start:end]))
            segments.append(segment[_simplify(segment, tolerance_deg)])
        start = int(end) if end < len(lon) and valid[end] else int(end) + 1
    coordinates: list[list[float]] = []
    for segment in segments:
        if coordinates:
            coordinates.append([np.nan, np.nan])
        coordinates.extend(segment.tolist())
    points = np.asarray(coordinates, dtype=float).reshape(-1, 2)
    return {
        "longitude_deg": points[:, 0],
        "latitude_deg": points[:, 1],
        "source_count": len(lon),
        "display_count": len(points),
        "breaks": reasons,
        "tolerance_deg": tolerance_deg,
        "sampling": "完整保存样本独立按投影几何简化；不生成新轨道点；"
        "日期变更线、极区经度奇点和稀疏采样处断线",
    }
