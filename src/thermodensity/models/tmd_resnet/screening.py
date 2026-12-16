"""Screen individual OMNI minutes before history means, following the author NaN mean.

No statistical spike clipping: real storms remain real. Only empty windows need interpolation.
"""

import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import numpy as np

from thermodensity.core.exceptions import DriverError
from thermodensity.core.schemas import SourceRecord
from thermodensity.data.types import EPOCH
from thermodensity.models.base import ResolvedDrivers
from thermodensity.models.tmd_resnet.features import MINUTE, history_windows

ALGORITHM = "omni_1min_valid_mean_linear_v3"
LEGACY_ALGORITHM = "omni_1min_valid_mean_v1"
FILL_PRODUCT = "tmd-omni-1min-window-linear"
FILL_VERSION = "window_linear_v1"
SCREENED_NAMES = frozenset({"bx", "by", "bz", "sw_n", "sw_v", "sw_t"})
FILL_VALUES = {
    "bx": 9999.99,
    "by": 9999.99,
    "bz": 9999.99,
    "sw_n": 999.99,
    "sw_v": 99999.9,
    "sw_t": 9999999.0,
}


MANUAL_FILL_VALUES = {**FILL_VALUES, "f107": 999.9, "f107a": 999.9}


def check_manual_fill(name: str, values: object, *, hypothetical: bool = False) -> str | None:
    """Inspect supplied components before interpolation. Never clip nearby extremes."""
    marker = MANUAL_FILL_VALUES.get(name)
    if marker is None:
        return None
    data = np.asarray(values, dtype=np.float64)
    if not np.any((data == marker) | (data == float(np.float32(marker)))):
        return None
    message = f"TMD {name} 与 OMNI 缺测码 {marker} 相同"
    if not hypothetical:
        raise DriverError(message + "，请核对原始数据或明确标记为假设值")
    return message + "，仅按明确声明的假设值计算"


@dataclass(frozen=True)
class ScreenedHistory:
    values: dict[datetime, tuple[float, ...]]
    used: frozenset[datetime]
    excluded: dict[datetime, str]
    statistics: dict[str, Any]


def invalid_minutes(
    values: dict[datetime, float],
    name: str,
    bounds: tuple[float, float],
    sources: tuple[SourceRecord, ...],
) -> dict[datetime, str]:
    if name not in SCREENED_NAMES:
        raise ValueError(f"No minute-screening rule for {name}")
    bad_quality: dict[datetime, str] = {}
    for source in sources:
        bad = source.quality_conditions() & {"missing", "fill_value", "suspect"}
        if bad:
            reason = "+".join(sorted(bad))
            bad_quality.update(dict.fromkeys(source.source_time_tags, reason))
    excluded = {}
    fill = FILL_VALUES[name]
    for stamp, value in values.items():
        if stamp.second or stamp.microsecond:
            raise ValueError("TMD histories require native 1 minute UTC labels")
        if stamp in bad_quality:
            excluded[stamp] = bad_quality[stamp]
        elif not np.isfinite(value):
            excluded[stamp] = "nonfinite"
        elif value in (fill, float(np.float32(fill))):
            excluded[stamp] = "fill_value"
        elif name in {"sw_n", "sw_v", "sw_t"} and value <= 0:
            excluded[stamp] = "nonpositive"
        elif not bounds[0] <= value <= bounds[1]:
            excluded[stamp] = "outside_sanity_bounds"
    return excluded


def observation_bracket(
    valid: list[datetime], target: datetime
) -> tuple[datetime, datetime] | None:
    from bisect import bisect_left

    i = bisect_left(valid, target)
    if i and i < len(valid):
        return valid[i - 1], valid[i]
    return None


def screen_history(
    values: dict[datetime, float],
    times: tuple[datetime, ...],
    name: str,
    bounds: tuple[float, float],
    sources: tuple[SourceRecord, ...],
    *,
    current_linear: bool = False,
) -> ScreenedHistory:
    excluded = invalid_minutes(values, name, bounds, sources)
    ordered = sorted(values)
    valid_times = [t for t in ordered if t not in excluded]
    valid = np.array([t not in excluded for t in ordered], dtype=bool)
    samples = np.array([values[t] if ok else 0.0 for t, ok in zip(ordered, valid, strict=True)])
    ticks = np.array([(t - EPOCH) // timedelta(microseconds=1) for t in ordered], dtype=np.int64)
    counts = np.concatenate(([0], np.cumsum(valid, dtype=np.int64)))
    used: set[datetime] = set()
    results = {}
    valid_counts = []
    excluded_counts = []
    needed = np.zeros(len(ordered), dtype=bool)
    interpolations: list[dict[str, Any]] = []
    history_fills: list[dict[str, Any]] = []
    for time in times:
        means = []
        point_counts = []
        point_excluded = []
        for index, (start, stop) in enumerate(history_windows(time, delayed=True)):
            expected = (stop - start) // MINUTE
            a = int(np.searchsorted(ticks, (start - EPOCH) // timedelta(microseconds=1)))
            b = int(np.searchsorted(ticks, (stop - EPOCH) // timedelta(microseconds=1)))
            needed[a:b] = True
            # First native label in [start, stop), including sub-minute requests.
            first = start.replace(second=0, microsecond=0)
            if start > first:
                first += MINUTE
            absent = expected - (b - a)
            if absent and current_linear:
                for offset in range(expected):
                    tag = first + offset * MINUTE
                    if tag not in values:
                        excluded[tag] = "missing_minute_label"
            elif absent:
                raise ValueError(
                    f"{name} missing minute labels UTC [{start.isoformat()}, {stop.isoformat()})"
                )
            count = int(counts[b] - counts[a])
            if not count:
                if current_linear:
                    # The mean of a linear sequence equals its midpoint value.
                    target = first + (expected - 1) * MINUTE / 2
                    bracket = observation_bracket(valid_times, target)
                    if bracket is None:
                        raise ValueError(
                            f"{name} cannot linearly fill window {index} UTC {start.isoformat()}: "
                            "no valid 1min OMNI bracket; "
                            "no extrapolation"
                        )
                    left, right = bracket
                    weight = (target - left) / (right - left)
                    value = (1 - weight) * values[left] + weight * values[right]
                    (history_fills if index else interpolations).append(
                        {
                            "model_time_utc": time,
                            "target_utc": target,
                            "window_index": index,
                            "window_start_utc": start,
                            "window_stop_utc": stop,
                            "value": value,
                            "left_utc": left,
                            "right_utc": right,
                            "left_value": values[left],
                            "right_value": values[right],
                            "left_weight": 1 - weight,
                            "right_weight": weight,
                            "bracket_seconds": (right - left).total_seconds(),
                            "quality_flag": "interpolated",
                            "method": "linear in physical units at mean minute label",
                        }
                    )
                    used.update(bracket)
                    means.append(float(value))
                    point_counts.append(0)
                    point_excluded.append(expected)
                    continue
                label = "current minute" if index == 0 else f"history window {index}"
                reasons = Counter(excluded[t] for t in ordered[a:b])
                if absent:
                    reasons["missing_minute_label"] += absent
                detail = ", ".join(f"{reason}={n}" for reason, n in sorted(reasons.items()))
                raise ValueError(
                    f"{name} {label} has no valid 1min samples UTC "
                    f"[{start.isoformat()}, {stop.isoformat()}); excluded: {detail}; "
                    f"model UTC={time.isoformat()} (OMNI delay=8min)"
                )
            # Subtracting large cumulative totals can erase a small valid minute.
            means.append(float(np.sum(samples[a:b], dtype=np.float64) / count))
            point_counts.append(count)
            point_excluded.append(int(expected - count))
        results[time] = tuple(means)
        valid_counts.append(point_counts)
        excluded_counts.append(point_excluded)
    relevant = {t for t, required in zip(ordered, needed, strict=True) if required}
    used.update(t for t in relevant if t not in excluded)
    excluded = {t: r for t, r in excluded.items() if t in relevant or t not in values}
    statistics = {
        "algorithm": ALGORITHM,
        "source_product": "OMNI_HRO_1MIN",
        "cadence_seconds": 60,
        "delay_minutes": 8,
        "time_utc": times,
        "expected_counts": [1, 180, 180, 180, 180, 1260, 1440],
        "valid_counts": valid_counts,
        "excluded_counts": excluded_counts,
        "unique_excluded_count": len(excluded),
        "excluded_by_reason": dict(Counter(excluded.values())),
        "excluded_minutes": [{"utc": t, "reason": r} for t, r in sorted(excluded.items())],
        "screening_bounds": bounds,
        "source_fill_value": FILL_VALUES[name],
        "minimum_valid_samples_per_window": 1,
        "current_gap_policy": "linear" if current_linear else "error",
        "history_interpolations": history_fills,
        "current_interpolations": interpolations,
        "method": (
            "history: independent per-parameter arithmetic mean of valid original minutes; "
            "empty windows: explicit two-sided linear fill if enabled; no extrapolation"
        ),
    }
    return ScreenedHistory(results, frozenset(used), excluded, statistics)


def screening_summaries(drivers: ResolvedDrivers) -> dict[str, Any]:
    summaries = {}
    for trace in drivers.provenance:
        if trace.parameter not in SCREENED_NAMES or not trace.method:
            continue
        try:
            stats = json.loads(trace.method)
        except json.JSONDecodeError:
            continue  # Old runs/Manual inputs do not carry minute aggregation statistics.
        if not isinstance(stats, dict) or stats.get("algorithm") not in {
            ALGORITHM,
            LEGACY_ALGORITHM,
            "omni_1min_valid_mean_current_linear_v2",
        }:
            continue
        expected = np.asarray(stats["expected_counts"], dtype=float)
        counts = np.asarray(stats["valid_counts"], dtype=float)
        filled_nodes = {
            p["model_time_utc"]
            for key in ("current_interpolations", "history_interpolations")
            for p in stats.get(key, [])
        }
        # Counts describe native windows. The warning must name the actual
        # requested UTCs whose interpolation used one of those windows.
        affected = filled_nodes
        if filled_nodes and "time_sampling" in stats:
            affected = {
                p["time_utc"]
                for p in stats["time_sampling"]["brackets"]
                if p["left_utc"] in filled_nodes or p["right_utc"] in filled_nodes
            }
        summaries[trace.parameter] = {
            "algorithm": stats["algorithm"],
            "unique_excluded_count": stats["unique_excluded_count"],
            "excluded_by_reason": stats["excluded_by_reason"],
            "minimum_valid_fraction": float(np.min(counts[:, 1:] / expected[1:])),
            "history_interpolated_count": len(stats.get("history_interpolations", [])),
            "interpolated_model_times_utc": sorted(affected),
            "current_interpolated_count": len(
                {p["target_utc"] for p in stats.get("current_interpolations", [])}
            ),
        }
    return summaries
