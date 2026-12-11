"""Bounded native-minute endpoint lookup and explicit current-only fill provenance."""

from datetime import datetime

from thermodensity.core.operation import checkpoint
from thermodensity.core.schemas import SourceRecord
from thermodensity.data.types import Product
from thermodensity.models.drivers.database import DatabaseDriverReader, IndexedValues
from thermodensity.models.drivers.nrlmsis_database import sources_for
from thermodensity.models.tmd_resnet.features import MINUTE
from thermodensity.models.tmd_resnet.screening import (
    CURRENT_FILL_PRODUCT,
    CURRENT_SEARCH_MINUTES,
    ScreenedHistory,
    current_bracket,
    current_targets,
    invalid_minutes,
)


def with_current_neighbors(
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
    def unresolved() -> set[datetime]:
        bad = invalid_minutes(indexed.values, name, bounds, indexed.sources)
        valid = sorted(indexed.values.keys() - bad.keys())
        return {
            t
            for t in current_targets(times)
            if (t not in indexed.values or t in bad) and current_bracket(valid, t) is None
        }

    # Consult the whole bounded local neighbourhood first. Online lookup expands
    # only when necessary; archived fill values do not trigger repeated downloads.
    for radius, online in [
        (CURRENT_SEARCH_MINUTES, False),
        (1, synchronize),
        (5, synchronize),
        (30, synchronize),
        (CURRENT_SEARCH_MINUTES, synchronize),
    ]:
        checkpoint()
        pending = unresolved()
        if not pending:
            break
        if not online and radius != CURRENT_SEARCH_MINUTES:
            continue
        tags = (
            {t + offset * MINUTE for t in pending for offset in range(-radius, radius + 1)}
            - indexed.values.keys()
            - current_targets(times)  # already offered to the initial synchronization
        )
        if not tags:
            continue
        extra = reader.read(
            product,
            parameter,
            tags,
            unit,
            synchronize=online,
            retain_invalid=True,
            allow_missing=True,
        )
        indexed = IndexedValues(
            indexed.values | extra.values,
            sources_for(indexed.sources, indexed.values.keys() - extra.values.keys())
            + extra.sources,
        )
        if not synchronize:
            break
    return indexed


def current_fill_sources(
    history: ScreenedHistory, sources: tuple[SourceRecord, ...]
) -> tuple[SourceRecord, ...]:
    """Keep original endpoint evidence and attach a separately labelled derived record.

    Raw fill samples remain in the method's excluded_source_records, never as
    model-used valid observations. Derived fills are not written to observations.
    """
    used = sources_for(sources, set(history.used))
    fills = history.statistics["current_interpolations"]
    if not fills:
        return used
    targets = tuple(sorted({p["target_utc"] for p in fills}))
    derived = SourceRecord(
        data_source="studio",
        product_id=CURRENT_FILL_PRODUCT,
        quality_flags=("derived", "interpolated"),
        interpolation_status="filled",
        source_version="current_linear_v1",
        prediction_status="not_predicted",
        source_time_tags=targets,
        affected_time_windows=tuple(
            f"[{t.isoformat()}, {(t + MINUTE).isoformat()})" for t in targets
        ),
    )
    return (*used, derived)
