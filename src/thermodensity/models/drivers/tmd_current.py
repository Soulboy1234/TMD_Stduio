"""Find original OMNI endpoints for missing current minutes and empty histories."""

from bisect import bisect_left
from datetime import datetime

from thermodensity.core.operation import checkpoint
from thermodensity.core.schemas import SourceRecord
from thermodensity.data.coverage import merge_windows
from thermodensity.data.types import Product, TimeWindow
from thermodensity.models.drivers.database import DatabaseDriverReader, IndexedValues
from thermodensity.models.drivers.nrlmsis_database import sources_for
from thermodensity.models.tmd_resnet.features import MINUTE, history_windows
from thermodensity.models.tmd_resnet.screening import (
    FILL_PRODUCT,
    FILL_VERSION,
    ScreenedHistory,
    invalid_minutes,
)


def with_window_neighbors(
    reader: DatabaseDriverReader,
    indexed: IndexedValues,
    product: Product,
    parameter: str,
    unit: str,
    times: tuple[datetime, ...],
    name: str,
    bounds: tuple[float, float],
    *,
    synchronize: bool,
) -> IndexedValues:
    bad = invalid_minutes(indexed.values, name, bounds, indexed.sources)
    valid = sorted(indexed.values.keys() - bad.keys())
    windows = [history_windows(t, delayed=True) for t in times]
    spans = merge_windows(TimeWindow(w[-1][0], w[0][1]) for w in windows)
    # An empty window needs extra reads only on sides without an observation
    # inside this contiguous request. Collapse shared edges across a whole batch.
    edges: set[tuple[datetime, bool]] = set()
    starts = [span.start for span in spans]
    for group in windows:
        span = spans[bisect_left(starts, group[0][1]) - 1]
        for start, stop in group:
            i = bisect_left(valid, start)
            if i < len(valid) and valid[i] < stop:
                continue
            if not i or valid[i - 1] < span.start:
                edges.add((span.start, True))
            if i == len(valid) or valid[i] >= span.end:
                edges.add((span.end, False))

    def extend(tags: set[datetime], online: bool) -> bool:
        nonlocal indexed
        extra = reader.read(
            product,
            parameter,
            tags,
            unit,
            synchronize=online,
            retain_invalid=True,
            allow_missing=True,
        )
        rejected = invalid_minutes(extra.values, name, bounds, extra.sources)
        indexed = IndexedValues(
            indexed.values | extra.values,
            sources_for(indexed.sources, indexed.values.keys() - extra.values.keys())
            + extra.sources,
        )
        return bool(extra.values.keys() - rejected.keys())

    for edge, before in sorted(edges):
        boundary = edge
        while True:
            checkpoint()
            tag = reader.data.repository.neighboring_time(
                product, parameter, unit, boundary, before=before
            )
            if tag is None:
                break
            if extend({tag}, False):
                break
            boundary = tag if before else tag + MINUTE
        if tag is not None or not synchronize:
            continue
        # Bound network work only. Never re-fetch archived bad minutes.
        origin = edge.replace(second=0, microsecond=0)
        if origin < edge:
            origin += MINUTE
        offset = 0
        for radius in (5, 60, 360, 1440, 4320, 10080):
            checkpoint()
            tags = {origin + (-i - 1 if before else i) * MINUTE for i in range(offset, radius)}
            offset = radius
            missing = tags - indexed.values.keys()
            if missing and extend(missing, True):
                break
    return indexed


def window_fill_sources(
    history: ScreenedHistory, sources: tuple[SourceRecord, ...]
) -> tuple[SourceRecord, ...]:
    """Keep original endpoint evidence and attach a separately labelled derived record.

    Raw fill samples remain in the method's excluded_source_records, never as
    model-used valid observations. Derived fills are not written to observations.
    """
    used = sources_for(sources, set(history.used))
    fills = (
        history.statistics["current_interpolations"] + history.statistics["history_interpolations"]
    )
    if not fills:
        return used
    targets = tuple(sorted({p["target_utc"] for p in fills}))
    derived = SourceRecord(
        data_source="studio",
        product_id=FILL_PRODUCT,
        quality_flags=("derived", "interpolated"),
        interpolation_status="filled",
        source_version=FILL_VERSION,
        prediction_status="not_predicted",
        source_time_tags=targets,
        affected_time_windows=tuple(
            f"[{p['window_start_utc'].isoformat()}, {p['window_stop_utc'].isoformat()})"
            for p in fills
        ),
    )
    return (*used, derived)
