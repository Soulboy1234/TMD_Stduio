"""Screen individual OMNI minutes before history means, following the author NaN mean.

No statistical spike clipping: real storms remain real. Invalid current samples and
empty historical windows are errors. Every original minute label must be present.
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

ALGORITHM = "omni_1min_valid_mean_v1"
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


def screen_history(
    values: dict[datetime, float],
    times: tuple[datetime, ...],
    name: str,
    bounds: tuple[float, float],
    sources: tuple[SourceRecord, ...],
) -> ScreenedHistory:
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
    ordered = sorted(values)
    valid = np.array([t not in excluded for t in ordered])
    samples = np.array([values[t] if ok else 0.0 for t, ok in zip(ordered, valid, strict=True)])
    ticks = np.array([(t - EPOCH) // timedelta(microseconds=1) for t in ordered], dtype=np.int64)
    sums = np.concatenate(([0.0], np.cumsum(samples, dtype=np.float64)))
    counts = np.concatenate(([0], np.cumsum(valid, dtype=np.int64)))
    used: set[datetime] = set()
    results = {}
    valid_counts = []
    excluded_counts = []
    for time in times:
        means = []
        point_counts = []
        point_excluded = []
        for index, (start, stop) in enumerate(history_windows(time, delayed=True)):
            expected = (stop - start) // MINUTE
            a = int(np.searchsorted(ticks, (start - EPOCH) // timedelta(microseconds=1)))
            b = int(np.searchsorted(ticks, (stop - EPOCH) // timedelta(microseconds=1)))
            if b - a != expected:
                raise ValueError(
                    f"{name} missing minute labels UTC [{start.isoformat()}, {stop.isoformat()})"
                )
            count = int(counts[b] - counts[a])
            if not count:
                label = "current minute" if index == 0 else f"history window {index}"
                reasons = Counter(excluded[t] for t in ordered[a:b])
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
    used.update(t for t, ok in zip(ordered, valid, strict=True) if ok)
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
        "source_fill_value": fill,
        "minimum_valid_samples_per_window": 1,
        "method": (
            "independent per-parameter arithmetic mean of valid physical minute samples; "
            "no interpolation or replacement"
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
        if not isinstance(stats, dict) or stats.get("algorithm") != ALGORITHM:
            continue
        expected = np.asarray(stats["expected_counts"], dtype=float)
        counts = np.asarray(stats["valid_counts"], dtype=float)
        summaries[trace.parameter] = {
            "algorithm": ALGORITHM,
            "unique_excluded_count": stats["unique_excluded_count"],
            "excluded_by_reason": stats["excluded_by_reason"],
            "minimum_valid_fraction": float(np.min(counts[:, 1:] / expected[1:])),
        }
    return summaries
