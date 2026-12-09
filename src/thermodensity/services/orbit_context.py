"""Read local observations beside a frozen orbit; never turn context into drivers."""

from datetime import UTC, datetime, timedelta
from threading import Event
from typing import Any

import numpy as np
import pandas as pd

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.data.types import TimeWindow
from thermodensity.services.data_service import DataService

PARAMETERS = ("AE", "SYM-H", "F10.7")


def observation_context(
    data: DataService,
    start: datetime,
    end: datetime,
    cancelled: Event,
    *,
    budget: int | None = 3000,
) -> dict[str, Any]:
    """Keep products separate, original UTCs, provenance, extrema and all gap breaks."""
    if budget is not None and not 4 <= budget <= 10000:
        raise ValueError("environment context: invalid display budget")

    def check() -> None:
        if cancelled.is_set():
            raise SimulationCancelled("环境观测读取已取消")

    check()
    # DataService windows are half-open; the orbit's final instant is inclusive.
    frame = data.query_dataframe(
        TimeWindow(start, max(start, end) + timedelta(microseconds=1)), parameters=PARAMETERS
    )
    check()
    lines = []
    for (parameter, source, product, cadence, unit), part in frame.groupby(
        ["parameter", "source", "product_id", "cadence_seconds", "unit"], sort=True
    ):
        check()
        part = part.sort_values("time_utc").reset_index(drop=True)
        times = pd.to_datetime(part.time_utc, utc=True)
        values = part.value.to_numpy(dtype=float).copy()
        values[~part.quality_flag.isin(["valid", "interpolated", "derived"])] = np.nan
        gaps = times.diff().dt.total_seconds().to_numpy() > int(str(cadence))
        invalid = ~np.isfinite(values)
        # A retained point starts a new segment if any original missing point or
        # missing interval intervened, even when display thinning omits that point.
        segments = np.cumsum(gaps | invalid | np.r_[False, invalid[:-1]])
        indices = np.arange(len(part))
        if budget is not None and len(part) > budget:
            selected: set[int] = set()
            for group in np.array_split(indices, budget // 4):
                check()
                selected.update((int(group[0]), int(group[-1])))
                valid = group[np.isfinite(values[group])]
                if len(valid):
                    selected.update(
                        (int(valid[np.argmin(values[valid])]), int(valid[np.argmax(values[valid])]))
                    )
            indices = np.array(sorted(selected))
        points = []
        previous_segment = None
        for count, index in enumerate(indices):
            if count % 512 == 0:
                check()
            row = part.iloc[int(index)]
            points.append(
                {
                    "time_utc": times.iloc[index].isoformat(),
                    "elapsed_s": (times.iloc[index].to_pydatetime() - start).total_seconds(),
                    "value": float(values[index]) if np.isfinite(values[index]) else None,
                    "break_before": previous_segment != int(segments[index]),
                    "quality": str(row.quality_flag),
                    "processing_level": str(row.processing_level),
                    "version": None if pd.isna(row.version_code) else str(row.version_code),
                    "revision_id": int(row.revision_id),
                    "file_sha256": str(row.sha256),
                    "raw_time": None if pd.isna(row.get("raw_time")) else str(row.raw_time),
                    "source_flag": None
                    if pd.isna(row.get("source_flag"))
                    else str(row.source_flag),
                }
            )
            previous_segment = int(segments[index])
        lines.append(
            {
                "parameter": str(parameter),
                "source": str(source),
                "product_id": str(product),
                "unit": str(unit),
                "cadence_seconds": int(str(cadence)),
                "original_count": len(part),
                "valid_count": int(np.isfinite(values).sum()),
                "source_urls": sorted(set(part.source_url.dropna().astype(str))),
                "points": points,
            }
        )
    check()
    return {
        "start_utc": start.isoformat(),
        "end_utc": end.isoformat(),
        "queried_at_utc": datetime.now(UTC).isoformat(),
        "series": lines,
        "missing": [name for name in PARAMETERS if not any(s["parameter"] == name for s in lines)],
        "sampling": "原始 UTC 样本；显示按分箱保留端点及极值，缺口断线，不插值"
        if budget is not None
        else "完整原始 UTC 样本，缺口不补值",
        "purpose": "本地环境观测，仅作对照；不是本次模型驱动快照，不反馈轨道计算；未联网下载",
    }
