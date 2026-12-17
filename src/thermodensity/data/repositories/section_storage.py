"""Lossless storage of large, separable (UTC, position) sample requests."""

from typing import Any

import numpy as np

from thermodensity.core.result import encode_json
from thermodensity.core.schemas import SimulationRequest
from thermodensity.core.section import MAX_SECTION_SAMPLES

_LAYOUT = "section_broadcast"
_COORDINATES = ("altitude_km", "latitude_deg", "longitude_deg")
_FIELDS = ("actual_driver_values", "driver_time_tags")


def _repeat(values: np.ndarray[Any, Any], first: np.ndarray[Any, Any]) -> bool:
    # Equality alone loses the sign of zero. UTC samples are already normalized.
    if values.dtype.kind == "f":
        return bool(np.all(values == first) and np.all(np.signbit(values) == np.signbit(first)))
    return bool(np.all(values == first))


def section_request(request: SimulationRequest, data: dict[str, Any]) -> dict[str, Any]:
    """Leave small, irregular and non-section requests in the original representation."""
    times = request.time_utc
    if times.ndim != 2 or not 4096 <= times.size <= MAX_SECTION_SAMPLES or min(times.shape) < 2:
        return data
    if not _repeat(times, times[:, :1]):
        return data
    packed = data.copy()
    for key in _COORDINATES:
        values = getattr(request, key)
        if not _repeat(values, values[:1]):
            return data
        packed[key] = data[key][:1]
    packed["time_utc"] = times[:, :1].tolist()
    packed[_LAYOUT] = {"version": 1, "shape": times.shape, **{key: [] for key in _FIELDS}}
    return packed


def driver_json(
    data: dict[str, Any], name: str, key: str, values: np.ndarray[Any, Any], full: Any
) -> str:
    """A varying value, a vector or a distinct tag axis retains its original shape."""
    layout = data.get(_LAYOUT)
    if (
        layout
        and values.shape == layout["shape"]
        and _repeat(values, values[:, :1])
        and (
            key != "driver_time_tags"
            or all(
                item is row[0] or item.isoformat() == row[0].isoformat()
                for row in full
                for item in row
            )
        )
    ):
        layout[key].append(name)
        return encode_json(values[:, :1].tolist())
    return encode_json(full)


def _columns(column: Any, rows: int, width: int) -> list[list[Any]]:
    if (
        not isinstance(column, list)
        or len(column) != rows
        or any(not isinstance(row, list) or len(row) != 1 for row in column)
    ):
        raise ValueError("剖面历史列长度不符")
    return [row * width for row in column]


def expand_section(data: dict[str, Any], inputs: list[dict[str, Any]] | None = None) -> None:
    """Expand only explicitly marked arrays. Bound dimensions before allocating."""
    if _LAYOUT not in data:
        return
    layout = data.pop(_LAYOUT)
    if not isinstance(layout, dict) or layout.get("version") != 1:
        raise ValueError("不支持的剖面历史格式")
    shape = layout.get("shape")
    if (
        not isinstance(shape, list)
        or len(shape) != 2
        or not all(type(n) is int and n >= 2 for n in shape)
        or shape[0] * shape[1] > MAX_SECTION_SAMPLES
    ):
        raise ValueError("剖面历史维度无效")
    rows, width = shape
    data["time_utc"] = _columns(data.get("time_utc"), rows, width)
    for key in _COORDINATES:
        axis = data.get(key)
        if (
            not isinstance(axis, list)
            or len(axis) != 1
            or not isinstance(axis[0], list)
            or len(axis[0]) != width
        ):
            raise ValueError("剖面历史坐标长度不符")
        data[key] = [axis[0].copy() for _ in range(rows)]
    if inputs is not None:
        by_name = {item["parameter"]: item for item in inputs}
        for key in _FIELDS:
            names = layout.get(key)
            if not isinstance(names, list) or any(
                not isinstance(name, str) or name not in by_name for name in names
            ):
                raise ValueError("剖面历史驱动清单无效")
            for name in names:
                item = by_name[name]
                item[key] = _columns(item[key], rows, width)
