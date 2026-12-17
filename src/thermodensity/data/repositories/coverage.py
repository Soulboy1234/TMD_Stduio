"""Compute coverage from current observations and persist audited checks."""

from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pandas as pd

from thermodensity.data.coverage import CoverageReport, CoverageSpan, CoverageState
from thermodensity.data.database.schema import connect, transaction
from thermodensity.data.types import Product, TimeWindow


class CoverageRepository:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path

    def check(
        self,
        product: Product,
        window: TimeWindow,
        parameters: tuple[str, ...],
        *,
        now: datetime,
        refresh_recent: timedelta,
        refresh_after: timedelta,
    ) -> CoverageReport:
        aligned = window.aligned(product.cadence_seconds)
        if aligned is None:
            return CoverageReport(product, window, parameters, now, ())
        with transaction(self.database_path) as connection:
            observed = connection.execute(
                """
                WITH samples AS (
                    SELECT source, parameter, time_utc, last_seen_at_utc, value, quality_flag,
                           time_utc >= ? AND last_seen_at_utc <= ?
                               AND processing_level <> 'definitive' AS refresh_due
                    FROM current_observations
                    WHERE source = ? AND product_id = ? AND cadence_seconds = ?
                        AND time_utc >= ? AND time_utc < ?
                        AND parameter IN (SELECT unnest(?::VARCHAR[]))
                ), states AS (
                    SELECT parameter, time_utc, last_seen_at_utc,
                        CASE
                            WHEN source = 'omni' AND quality_flag = 'fill_value' AND NOT refresh_due
                                THEN 'archived_fill'
                            WHEN value IS NULL OR quality_flag NOT IN ('valid', 'derived')
                                THEN 'missing'
                            WHEN refresh_due THEN 'stale'
                            ELSE 'available' END AS state
                    FROM samples
                ), islands AS (
                    SELECT *, time_utc - (? * INTERVAL '1 second') * row_number() OVER (
                        PARTITION BY parameter, state ORDER BY time_utc
                    ) AS island
                    FROM states
                )
                SELECT parameter, min(time_utc) AS start_utc, max(time_utc),
                       state, max(last_seen_at_utc)
                FROM islands GROUP BY parameter, state, island
                ORDER BY parameter, start_utc
                """,
                [
                    now - refresh_recent,
                    now - refresh_after,
                    product.source,
                    product.product_id,
                    product.cadence_seconds,
                    aligned.start,
                    aligned.end,
                    list(parameters),
                    product.cadence_seconds,
                ],
            ).fetchall()

            grouped: dict[str, list[CoverageSpan]] = {parameter: [] for parameter in parameters}
            for name, start, last, state, seen in observed:
                grouped[name].append(
                    CoverageSpan(
                        name,
                        TimeWindow(start, last + product.step),
                        CoverageState.MISSING if state == "archived_fill" else CoverageState(state),
                        seen,
                        archived_fill=state == "archived_fill",
                    )
                )

            report_spans = []
            for parameter in parameters:
                intervals: list[CoverageSpan] = []
                position = aligned.start
                for span in grouped[parameter]:
                    if position < span.window.start:
                        intervals.append(
                            CoverageSpan(
                                parameter,
                                TimeWindow(position, span.window.start),
                                CoverageState.MISSING,
                            )
                        )
                    intervals.append(span)
                    position = span.window.end
                if position < aligned.end:
                    intervals.append(
                        CoverageSpan(
                            parameter, TimeWindow(position, aligned.end), CoverageState.MISSING
                        )
                    )
                check_id = uuid4()
                connection.execute(
                    "INSERT INTO coverage_checks VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        check_id,
                        product.source,
                        product.product_id,
                        product.cadence_seconds,
                        parameter,
                        aligned.start,
                        aligned.end,
                        now,
                    ],
                )
                connection.executemany(
                    "INSERT INTO dataset_coverage VALUES (?, ?, ?, ?, ?)",
                    [
                        (
                            check_id,
                            span.window.start,
                            span.window.end,
                            span.state.value,
                            span.last_success_at_utc,
                        )
                        for span in intervals
                    ],
                )
                report_spans.extend(intervals)
            return CoverageReport(product, window, parameters, now, tuple(report_spans))

    def history(self, product: Product) -> pd.DataFrame:
        with connect(self.database_path) as connection:
            return connection.execute(
                """
                SELECT c.parameter, c.cadence_seconds, c.checked_at_utc,
                       d.start_utc, d.end_utc, d.state, d.last_success_at_utc
                FROM coverage_checks c JOIN dataset_coverage d USING (check_id)
                WHERE c.source = ? AND c.product_id = ? AND c.cadence_seconds = ?
                ORDER BY c.checked_at_utc, c.parameter, d.start_utc
                """,
                [product.source, product.product_id, product.cadence_seconds],
            ).fetchdf()

    def latest_checks(self) -> pd.DataFrame:
        with connect(self.database_path) as connection:
            return connection.execute("""
                WITH latest AS (
                    SELECT * FROM coverage_checks
                    QUALIFY row_number() OVER (
                        PARTITION BY source, product_id, cadence_seconds, parameter
                        ORDER BY checked_at_utc DESC, check_id DESC
                    ) = 1
                )
                SELECT c.source, c.product_id, c.cadence_seconds, c.parameter,
                       c.start_utc, c.end_utc, c.checked_at_utc,
                       bool_and(d.state <> 'missing') AS complete,
                       count_if(d.state = 'missing') AS missing_spans,
                       count_if(d.state = 'stale') AS stale_spans
                FROM latest c JOIN dataset_coverage d USING (check_id)
                GROUP BY ALL ORDER BY c.source, c.product_id, c.parameter
            """).fetchdf()
