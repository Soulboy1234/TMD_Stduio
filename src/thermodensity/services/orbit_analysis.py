"""Read-only, time-weighted revolution analysis of complete stored samples."""

from threading import Event
from typing import Any

import h5netcdf
import numpy as np

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.orbit.time_system import OrbitClock, utc
from thermodensity.services.orbit_store import OrbitStore


def time_mean(times: Any, values: Any, start: float, end: float) -> float | None:
    """Integrate a piecewise-linear stored curve, explicitly evaluating circle edges."""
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
        raise ValueError("orbit mean: circle not covered by saved samples")
    start, end = max(start, float(t[0])), min(end, float(t[-1]))
    inside = (t > start) & (t < end)
    axis = np.r_[start, t[inside], end]
    curve = np.r_[np.interp(start, t, v), v[inside], np.interp(end, t, v)]
    if not np.all(np.isfinite(curve)):
        return None
    return float(np.sum(np.diff(axis) * (curve[:-1] + curve[1:]) / 2) / (end - start))


def orbit_averages(store: OrbitStore, run_id: str, cancelled: Event) -> dict[str, Any]:
    def check() -> None:
        if cancelled.is_set():
            raise SimulationCancelled("逐圈平均计算已取消")

    check()
    manifest = store.manifest(run_id)
    columns: dict[str, list[np.ndarray[Any, Any]]] = {
        name: [] for name in ("elapsed_s", "altitude_m", "density_kg_m3")
    }
    with h5netcdf.File(store.directory(run_id) / "trajectory.nc", "r") as data:
        count = int(data.attrs["valid_count"])
        for offset in range(0, count, 4096):
            check()
            for name in columns:
                columns[name].append(
                    np.asarray(data.variables[name][offset : min(count, offset + 4096)])
                )
    arrays = {
        name: np.concatenate(parts) if parts else np.array([]) for name, parts in columns.items()
    }
    times = arrays["elapsed_s"]
    clock = OrbitClock(utc(manifest["epoch"]))
    rows = []
    reference = None
    undersampled = 0
    previous = -1.0
    for number, orbit in enumerate(manifest.get("diagnostics", {}).get("orbit_statistics", []), 1):
        check()
        start, end = float(orbit["start_s"]), float(orbit["end_s"])
        if start < previous - 1e-6:
            raise ValueError("orbit mean: overlapping circle boundaries")
        previous = end
        # Restrict each integral to its own raw samples plus edge neighbours.
        first = max(0, int(np.searchsorted(times, start, side="right")) - 1)
        last = min(len(times), int(np.searchsorted(times, end, side="left")) + 1)
        axis = times[first:last]
        mean_height = time_mean(axis, arrays["altitude_m"][first:last], start, end)
        densities = arrays["density_kg_m3"][first:last].copy()
        densities[densities < 0] = np.nan
        mean_density = time_mean(axis, densities, start, end)
        complete = bool(orbit["complete"])
        max_gap = float(np.max(np.diff(axis)))
        sparse = max_gap > (end - start) / 30
        undersampled += int(complete and sparse)
        if complete and reference is None and mean_height is not None:
            reference = (number, mean_height)
        rows.append(
            {
                "orbit": number,
                "complete": complete,
                "start_s": start,
                "end_s": end,
                "elapsed_s": (start + end) / 2,
                "duration_s": end - start,
                "time_utc": clock.at((start + end) / 2).isoformat(),
                "start_utc": clock.at(start).isoformat(),
                "end_utc": clock.at(end).isoformat(),
                "mean_altitude_m": mean_height,
                "mean_density_kg_m3": mean_density,
                "mean_altitude_change_m": mean_height - reference[1]
                if complete and reference is not None and mean_height is not None
                else None,
                "max_sample_gap_s": max_gap,
                "undersampled": sparse,
            }
        )
    return {
        "run_id": run_id,
        "rows": rows,
        "source_count": count,
        "complete_count": sum(row["complete"] for row in rows),
        "reference_orbit": reference[0] if reference else None,
        "orbit_definition": manifest.get("diagnostics", {}).get("orbit_definition"),
        "method": "完整保存样本按时间梯形积分 / 圈时长；仅在已记录圈界处线性求值，"
        "不补缺、不外推；趋势只显示完整圈，横轴为圈中点 UTC",
        "height_definition": "WGS84 椭球高度；高度变化相对于首个有效完整圈均高",
        "units": {
            "mean_altitude_m": "m",
            "mean_altitude_change_m": "m",
            "mean_density_kg_m3": "kg m-3",
        },
        "source_sha256": manifest["sha256"]["trajectory.nc"],
        "warnings": [
            f"{undersampled} 个完整圈每圈不足约 30 个样本，均值为稀疏样本的时间积分近似；"
            "可减小输出间隔重算"
        ]
        if undersampled
        else [],
    }
