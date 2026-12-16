"""Time-weighted revolution and UTC day analysis with a disposable, source-bound derived cache."""

import json
from collections.abc import Iterable
from datetime import timedelta
from hashlib import sha256
from math import atan2, degrees, hypot, isfinite
from threading import Event
from typing import Any

import h5netcdf
import numpy as np

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.core.files import atomic_output
from thermodensity.core.workspace_lock import database_root, workspace_lock
from thermodensity.orbit.time_system import OrbitClock, utc
from thermodensity.services.orbit_store import OrbitStore, unit

SCHEMA_VERSION = 3
MEAN_FIELDS = (
    "semimajor_axis_m",
    "altitude_m",
    "drag_semimajor_change_m",
    "longitude_deg",
    "latitude_deg",
    "density_kg_m3",
    "density_std_kg_m3",
    "drag_acceleration_m_s2",
    "cumulative_drag_delta_v_m_s",
    "drag_work_j_kg",
    "relative_speed_m_s",
    "period_s",
)
LOSS_FIELDS = {
    "mean_altitude_drop_m": "mean_altitude_m",
    "mean_semimajor_drop_m": "mean_semimajor_axis_m",
    "mean_drag_semimajor_drop_m": "mean_drag_semimajor_change_m",
    "mean_drag_reference_height_drop_m": "mean_drag_semimajor_change_m",  # h_ref = a - R
}


def time_mean(times: Any, values: Any, start: float, end: float) -> float | None:
    """Integrate a piecewise-linear stored curve, explicitly evaluating interval edges."""
    t, v = np.asarray(times, dtype=float), np.asarray(values, dtype=float)
    if (
        t.ndim != 1
        or t.shape != v.shape
        or len(t) < 2
        or not np.all(np.isfinite(t))
        or np.any(np.diff(t) <= 0)
    ):
        raise ValueError("orbit mean: require aligned, strictly increasing samples")
    if start < t[0] - 1e-6 or end > t[-1] + 1e-6 or end <= start:
        raise ValueError("orbit mean: interval not covered by saved samples")
    start, end = max(start, float(t[0])), min(end, float(t[-1]))
    inside = (t > start) & (t < end)
    axis = np.r_[start, t[inside], end]
    curve = np.r_[np.interp(start, t, v), v[inside], np.interp(end, t, v)]
    if not np.all(np.isfinite(curve)):
        return None
    return float(np.sum(np.diff(axis) * (curve[:-1] + curve[1:]) / 2) / (end - start))


def mean_losses(rows: list[dict[str, Any]], period: str = "orbit") -> list[dict[str, Any]]:
    """Loss is previous minus current mean, independently for each available field."""
    result = []
    previous: dict[str, Any] | None = None
    for row in rows:
        adjacent = (
            previous is not None
            and previous["complete"]
            and row["complete"]
            and row[period] == previous[period] + 1
            and abs(row["start_s"] - previous["end_s"]) < 0.5e-6
        )
        item = dict(row)
        for loss, name in LOSS_FIELDS.items():
            before = previous.get(name) if previous and adjacent else None
            now = row.get(name)
            item[loss] = (
                before - now
                if before is not None and now is not None and isfinite(before) and isfinite(now)
                else None
            )
        # The original previous_orbit field specifically identifies the height comparison.
        item[f"previous_{period}"] = (
            previous[period] if previous and item["mean_altitude_drop_m"] is not None else None
        )
        result.append(item)
        previous = row
    return result


def _encoded(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")


def orbit_averages(
    store: OrbitStore, run_id: str, cancelled: Event, *, recompute: bool = False
) -> dict[str, Any]:
    # Serialize cache publication with rename/purge; scientific files remain immutable.
    with workspace_lock(database_root(store.repository.database_path)):
        if cancelled.is_set():
            raise SimulationCancelled("逐圈和逐日平均计算已取消")
        manifest = store.manifest(run_id)
        cache = store.directory(run_id) / "orbit_averages.cache.json"
        if cache.is_symlink():
            raise ValueError("orbit: invalid averages cache path")
        if not recompute and cache.exists():
            try:
                saved = json.loads(cache.read_text("utf-8"))
                result = saved["result"]
                if (
                    saved["cache_version"] == 1
                    and saved["sources"] == manifest["sha256"]
                    and saved["result_sha256"] == sha256(_encoded(result)).hexdigest()
                    and result["schema_version"] == SCHEMA_VERSION
                    and result["run_id"] == run_id
                ):
                    return dict(result)
            except (OSError, ValueError, KeyError, TypeError):
                pass  # Derived cache only: invalid/old bytes are rebuilt from verified sources.
        result = _calculate_averages(store, run_id, cancelled, manifest)
        if cancelled.is_set():
            raise SimulationCancelled("逐圈和逐日平均计算已取消")
        saved = {
            "cache_version": 1,
            "sources": manifest["sha256"],
            "result_sha256": sha256(_encoded(result)).hexdigest(),
            "result": result,
        }
        with atomic_output(cache) as temporary:
            temporary.write_bytes(_encoded(saved) + b"\n")
        return result


def _days(clock: OrbitClock, times: np.ndarray[Any, Any]) -> Iterable[dict[str, Any]]:
    """Clip UTC calendar days to actual samples, including partial end days in exports."""
    if len(times) < 2:
        return
    start, stop = float(times[0]), float(times[-1])
    midnight = clock.at(start).replace(hour=0, minute=0, second=0, microsecond=0)
    while start < stop:
        left = round(clock.seconds(midnight), 6)
        midnight += timedelta(days=1)
        right = round(clock.seconds(midnight), 6)
        end = stop if abs(right - stop) < 0.5e-6 else min(stop, right)
        yield {
            "start_s": start,
            "end_s": end,
            "complete": abs(start - left) < 0.5e-6 and abs(end - right) < 0.5e-6,
        }
        start = end


def _longitude_mean(axis: Any, values: Any, start: float, end: float) -> float | None:
    # Average directions across the antimeridian. An opposing pair has no mean direction.
    angles = np.deg2rad(values)
    x = time_mean(axis, np.cos(angles), start, end)
    y = time_mean(axis, np.sin(angles), start, end)
    if x is None or y is None or hypot(x, y) <= 1e-12:
        return None
    return degrees(atan2(y, x))


def _statistics(
    arrays: dict[str, np.ndarray[Any, Any]],
    clock: OrbitClock,
    intervals: Iterable[dict[str, Any]],
    period: str,
    cancelled: Event,
    initial_period_s: float | None = None,
) -> dict[str, Any]:
    times = arrays["elapsed_s"]
    rows = []
    undersampled = 0
    previous = -1.0
    for number, interval in enumerate(intervals, 1):
        if cancelled.is_set():
            raise SimulationCancelled("逐圈和逐日平均计算已取消")
        start, end = float(interval["start_s"]), float(interval["end_s"])
        if start < previous - 1e-6:
            raise ValueError("orbit mean: overlapping interval boundaries")
        previous = end
        # Use the original samples inside this interval and one neighbour at each edge.
        first = max(0, int(np.searchsorted(times, start, side="right")) - 1)
        last = min(len(times), int(np.searchsorted(times, end, side="left")) + 1)
        axis = times[first:last]
        means: dict[str, float | None] = {}
        for name in MEAN_FIELDS:
            mean = _longitude_mean if name == "longitude_deg" else time_mean
            means[f"mean_{name}"] = (
                mean(axis, arrays[name][first:last], start, end) if name in arrays else None
            )
        complete = bool(interval["complete"])
        max_gap = float(np.max(np.diff(axis)))
        sparse = max_gap > (initial_period_s or end - start) / 30
        undersampled += int(complete and sparse)
        middle = (start + end) / 2
        rows.append(
            {
                period: number,
                "complete": complete,
                "start_s": start,
                "end_s": end,
                "elapsed_s": middle,
                "duration_s": end - start,
                "time_utc": clock.at(middle).isoformat(),
                "start_utc": clock.at(start).isoformat(),
                "end_utc": clock.at(end).isoformat(),
                **means,
                "max_sample_gap_s": max_gap,
                "undersampled": sparse,
            }
        )
    label = "完整圈" if period == "orbit" else "完整 UTC 日"
    return {
        "rows": mean_losses(rows, period),
        "complete_count": sum(row["complete"] for row in rows),
        "units": {
            **{f"mean_{name}": unit(name) for name in MEAN_FIELDS},
            **{name: f"m/{period}" for name in LOSS_FIELDS},
        },
        "warnings": [
            f"{undersampled} 个{label}的采样间隔较大，时间均值精度受限，可减小输出间隔重算"
        ]
        if undersampled
        else [],
    }


def _calculate_averages(
    store: OrbitStore, run_id: str, cancelled: Event, manifest: dict[str, Any]
) -> dict[str, Any]:
    if cancelled.is_set():
        raise SimulationCancelled("逐圈和逐日平均计算已取消")
    with h5netcdf.File(store.directory(run_id) / "trajectory.nc", "r") as data:
        count = int(data.attrs["valid_count"])
        # Optional columns may be absent on older runs or when the model has no spread.
        arrays = {
            name: np.empty(count) for name in ("elapsed_s", *MEAN_FIELDS) if name in data.variables
        }
        for offset in range(0, count, 4096):
            if cancelled.is_set():
                raise SimulationCancelled("逐圈和逐日平均计算已取消")
            part = slice(offset, min(count, offset + 4096))
            for name, column in arrays.items():
                column[part] = data.variables[name][part]
    for name in ("density_kg_m3", "density_std_kg_m3"):
        if name in arrays:
            arrays[name][arrays[name] < 0] = np.nan
    clock = OrbitClock(utc(manifest["epoch"]))
    diagnostics = manifest.get("diagnostics", {})
    orbits = _statistics(arrays, clock, diagnostics.get("orbit_statistics", []), "orbit", cancelled)
    daily = _statistics(
        arrays,
        clock,
        _days(clock, arrays["elapsed_s"]),
        "day",
        cancelled,
        diagnostics.get("initial_period_s"),
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        **orbits,
        "daily": daily,
        "source_count": count,
        "source_sha256": manifest["sha256"]["trajectory.nc"],
        "orbit_definition": diagnostics.get("orbit_definition"),
        "method": "按完整保存样本做时间加权梯形积分，区间边界线性求值，不补缺、不外推。"
        "趋势只显示完整圈或完整 UTC 自然日，横轴取区间中点。经度按正余弦求圆均值。",
        "height_definition": "高度为 WGS84 椭球高。仅阻力高度采用参考高度 a−R，"
        "其损失等于仅阻力半长轴损失。",
        "height_drop_definition": "损失为上一相邻完整区间均值减当前均值，下降为正，上升为负。"
        "首个区间、部分区间、缺测或断档时不补差。",
        "drag_drop_definition": "仅阻力损失取累计阻力半长轴贡献的相邻时间均值之差，"
        "不代表有阻力与无阻力两条轨道之间的椭球高差。",
    }
