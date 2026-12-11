"""Screen individual OMNI minutes before history means, following the author NaN mean.

No statistical spike clipping: real storms remain real. Current-only interpolation
is explicit; history means always exclude original bad samples.
"""

import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import numpy as np

from thermodensity.core.schemas import SourceRecord
from thermodensity.data.types import EPOCH
from thermodensity.models.base import ResolvedDrivers
from thermodensity.models.tmd_resnet.features import MINUTE, history_windows

ALGORITHM = "omni_1min_valid_mean_current_linear_v2"
LEGACY_ALGORITHM = "omni_1min_valid_mean_v1"
CURRENT_SEARCH_MINUTES = 180
CURRENT_FILL_PRODUCT = "tmd-omni-1min-current-linear"
SCREENED_NAMES = frozenset({"bx", "by", "bz", "sw_n", "sw_v", "sw_t"})
FILL_VALUES = {
    "bx": 9999.99,
    "by": 9999.99,
    "bz": 9999.99,
    "sw_n": 999.99,
    "sw_v": 99999.9,
    "sw_t": 9999999.0,
}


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


def current_targets(times: tuple[datetime, ...]) -> set[datetime]:
    return {history_windows(t, delayed=True)[0][0] for t in times}


def current_bracket(valid: list[datetime], target: datetime) -> tuple[datetime, datetime] | None:
    from bisect import bisect_left

    i = bisect_left(valid, target)
    limit = CURRENT_SEARCH_MINUTES * MINUTE
    if i and i < len(valid) and target - valid[i - 1] <= limit and valid[i] - target <= limit:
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
    absent_current = current_targets(times) - values.keys() if current_linear else set()
    excluded.update(dict.fromkeys(absent_current, "missing_minute_label"))
    ordered = sorted(values)
    valid_times = [t for t in ordered if t not in excluded]
    valid = np.array([t not in excluded for t in ordered])
    samples = np.array([values[t] if ok else 0.0 for t, ok in zip(ordered, valid, strict=True)])
    ticks = np.array([(t - EPOCH) // timedelta(microseconds=1) for t in ordered], dtype=np.int64)
    sums = np.concatenate(([0.0], np.cumsum(samples, dtype=np.float64)))
    counts = np.concatenate(([0], np.cumsum(valid, dtype=np.int64)))
    used: set[datetime] = set()
    results = {}
    valid_counts = []
    excluded_counts = []
    needed = np.zeros(len(ordered), dtype=bool)
    interpolations = []
    for time in times:
        means = []
        point_counts = []
        point_excluded = []
        for index, (start, stop) in enumerate(history_windows(time, delayed=True)):
            expected = (stop - start) // MINUTE
            a = int(np.searchsorted(ticks, (start - EPOCH) // timedelta(microseconds=1)))
            b = int(np.searchsorted(ticks, (stop - EPOCH) // timedelta(microseconds=1)))
            needed[a:b] = True
            absent = sum(start <= t < stop for t in absent_current)
            if b - a + absent != expected:
                raise ValueError(
                    f"{name} missing minute labels UTC [{start.isoformat()}, {stop.isoformat()})"
                )
            count = int(counts[b] - counts[a])
            if not count:
                if index == 0 and current_linear:
                    bracket = current_bracket(valid_times, start)
                    if bracket is None:
                        raise ValueError(
                            f"{name} cannot linearly fill current minute UTC {start.isoformat()}: "
                            f"no valid 1min OMNI bracket within ±{CURRENT_SEARCH_MINUTES}min; "
                            "no extrapolation"
                        )
                    left, right = bracket
                    weight = (start - left) / (right - left)
                    value = (1 - weight) * values[left] + weight * values[right]
                    interpolations.append(
                        {
                            "model_time_utc": time,
                            "target_utc": start,
                            "value": value,
                            "left_utc": left,
                            "right_utc": right,
                            "left_value": values[left],
                            "right_value": values[right],
                            "left_weight": 1 - weight,
                            "right_weight": weight,
                            "bracket_seconds": (right - left).total_seconds(),
                            "quality_flag": "interpolated",
                            "method": "linear in physical units; current only",
                        }
                    )
                    used.update(bracket)
                    means.append(float(value))
                    point_counts.append(0)
                    point_excluded.append(1)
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
            means.append(float((sums[b] - sums[a]) / count))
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
        "current_search_minutes_each_side": CURRENT_SEARCH_MINUTES,
        "current_interpolations": interpolations,
        "method": (
            "history: independent per-parameter arithmetic mean of valid original minutes; "
            "current only: explicit two-sided linear fill if enabled; no extrapolation"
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
        }:
            continue
        expected = np.asarray(stats["expected_counts"], dtype=float)
        counts = np.asarray(stats["valid_counts"], dtype=float)
        summaries[trace.parameter] = {
            "algorithm": stats["algorithm"],
            "unique_excluded_count": stats["unique_excluded_count"],
            "excluded_by_reason": stats["excluded_by_reason"],
            "minimum_valid_fraction": float(np.min(counts[:, 1:] / expected[1:])),
            "current_interpolated_count": len(
                {p["target_utc"] for p in stats.get("current_interpolations", [])}
            ),
        }
    return summaries
