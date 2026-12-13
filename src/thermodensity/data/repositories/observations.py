"""Observation revisions, raw provenance, job logging and filtered reads."""

from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from uuid import UUID, uuid4

import duckdb
import pandas as pd

from thermodensity.core.exceptions import StorageError
from thermodensity.data.database.schema import connect, initialize_database, transaction
from thermodensity.data.ingestion.archive import RawFile
from thermodensity.data.types import EPOCH, FIELDS, Observation, Product, TimeWindow


class DownloadStatus(StrEnum):
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"

    @property
    def retryable(self) -> bool:
        return self in {self.FAILED, self.CANCELLED, self.INTERRUPTED}


_BATCH_COLUMNS = {
    "time_utc": "TIMESTAMPTZ",
    "parameter": "VARCHAR",
    "value": "DOUBLE",
    "unit": "VARCHAR",
    "coordinate_system": "VARCHAR",
    "raw_time": "VARCHAR",
    "raw_value": "VARCHAR",
    "raw_unit": "VARCHAR",
    "conversion": "VARCHAR",
    "quality_flag": "VARCHAR",
    "processing_level": "VARCHAR",
    "priority": "INTEGER",
    "version_code": "VARCHAR",
    "source_flag": "VARCHAR",
}
_CONTENT_COLUMNS = (
    "value",
    "raw_time",
    "raw_value",
    "raw_unit",
    "conversion",
    "quality_flag",
    "version_code",
    "source_flag",
)


def _stage_observations(
    connection: duckdb.DuckDBPyConnection,
    product: Product,
    window: TimeWindow,
    rows: Sequence[Observation],
) -> None:
    by_key: dict[tuple[datetime, str, str], Observation] = {}
    for row in rows:
        if (
            row.parameter not in product.parameters
            or not window.contains(row.time_utc)
            or (row.time_utc - EPOCH) % product.step
        ):
            raise StorageError("Observation is outside its product, cadence or request window")
        key = (row.time_utc, row.parameter, row.processing_level)
        if key in by_key and by_key[key] != row:
            raise StorageError("Conflicting observations for the same source time and level")
        by_key[key] = row

    staged = [
        (
            row.time_utc,
            row.parameter,
            row.value,
            FIELDS[row.parameter].unit,
            FIELDS[row.parameter].coordinate_system,
            row.raw_time,
            row.raw_value,
            row.raw_unit,
            row.conversion,
            row.quality_flag.value,
            row.processing_level.value,
            row.processing_level.priority,
            row.version_code,
            row.source_flag,
        )
        for row in by_key.values()
    ]
    projections = ", ".join(
        f"unnest(?::{dtype}[]) AS {column}" for column, dtype in _BATCH_COLUMNS.items()
    )
    connection.execute(
        f"CREATE TEMP TABLE incoming AS SELECT {projections}", list(zip(*staged, strict=True))
    )


def _record_revisions(
    connection: duckdb.DuckDBPyConnection,
    job_id: UUID,
    product: Product,
    source_file_id: str,
    finished: datetime,
) -> None:
    contents_equal = " AND ".join(
        f"incoming.{column} IS NOT DISTINCT FROM old.{column}" for column in _CONTENT_COLUMNS
    )
    connection.execute(
        f"""
        CREATE TEMP TABLE classified AS
        SELECT incoming.*,
               CASE WHEN {contents_equal} THEN old.revision_id END AS duplicate_id
        FROM incoming
        LEFT JOIN observation_revisions old
          ON old.source = ? AND old.product_id = ? AND old.cadence_seconds = ?
         AND old.time_utc = incoming.time_utc AND old.parameter = incoming.parameter
         AND old.processing_level = incoming.processing_level
        QUALIFY row_number() OVER (
            PARTITION BY incoming.time_utc, incoming.parameter, incoming.processing_level
            ORDER BY old.revision_id DESC
        ) = 1
        """,
        [product.source, product.product_id, product.cadence_seconds],
    )
    connection.execute(
        """
        UPDATE observation_revisions AS revisions
        SET last_seen_at_utc = greatest(last_seen_at_utc, ?)
        FROM classified WHERE revisions.revision_id = classified.duplicate_id
        """,
        [finished],
    )
    columns = ", ".join(_BATCH_COLUMNS)
    connection.execute(
        f"""
        INSERT INTO observation_revisions (
            source, product_id, cadence_seconds, source_file_id,
            job_id, ingested_at_utc, last_seen_at_utc, {columns}
        )
        SELECT ?, ?, ?, ?, ?, ?, ?, {columns}
        FROM classified WHERE duplicate_id IS NULL
        """,
        [
            product.source,
            product.product_id,
            product.cadence_seconds,
            source_file_id,
            job_id,
            finished,
            finished,
        ],
    )


def _finish_job(
    connection: duckdb.DuckDBPyConnection,
    job_id: UUID,
    finished: datetime,
    attempts: int,
    status: str,
    count: int,
    message: str | None,
    files: Sequence[RawFile],
) -> None:
    updated = connection.execute(
        """
        UPDATE download_jobs
        SET finished_at_utc = ?, attempts = ?, status = ?, row_count = ?, error_message = ?
        WHERE job_id = ? AND status = 'running'
        RETURNING job_id
        """,
        [finished, attempts, status, count, message, job_id],
    ).fetchone()
    if updated is None:
        raise StorageError("Download job is absent or no longer running")
    for raw in files:
        connection.execute(
            """
            INSERT INTO raw_files VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (source_file_id) DO NOTHING
            """,
            [
                raw.source_file_id,
                raw.sha256,
                raw.byte_count,
                raw.source_url,
                raw.relative_path,
                raw.media_type,
                raw.etag,
                raw.last_modified,
                raw.downloaded_at_utc,
            ],
        )
        connection.execute(
            "INSERT INTO download_job_files VALUES (?, ?, ?)",
            [job_id, raw.source_file_id, raw.role],
        )


class ObservationRepository:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        initialize_database(database_path)

    def start_job(self, product: Product, window: TimeWindow, started: datetime) -> UUID:
        job_id = uuid4()
        with transaction(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO download_jobs (
                    job_id, source, product_id, cadence_seconds, requested_start_utc,
                    requested_end_utc, started_at_utc, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'running')
                """,
                [
                    job_id,
                    product.source,
                    product.product_id,
                    product.cadence_seconds,
                    window.start,
                    window.end,
                    started,
                ],
            )
        return job_id

    def complete_job(
        self,
        job_id: UUID,
        product: Product,
        window: TimeWindow,
        rows: Sequence[Observation],
        files: Sequence[RawFile],
        finished: datetime,
        attempts: int,
    ) -> None:
        artifact = next((raw for raw in files if raw.role == "data"), None)
        if rows and artifact is None:
            raise StorageError("A data snapshot is required for persisted observations")
        with transaction(self.database_path) as connection:
            job_scope = connection.execute(
                """
                SELECT source, product_id, cadence_seconds, requested_start_utc, requested_end_utc
                FROM download_jobs WHERE job_id = ?
                """,
                [job_id],
            ).fetchone()
            if job_scope != (
                product.source,
                product.product_id,
                product.cadence_seconds,
                window.start,
                window.end,
            ):
                raise StorageError("Download job does not match the product or requested window")
            if rows:
                _stage_observations(connection, product, window, rows)
            _finish_job(connection, job_id, finished, attempts, "success", len(rows), None, files)
            if rows and artifact is not None:
                _record_revisions(connection, job_id, product, artifact.source_file_id, finished)

    def fail_job(
        self,
        job_id: UUID,
        finished: datetime,
        attempts: int,
        message: str,
        files: Sequence[RawFile] = (),
    ) -> None:
        with transaction(self.database_path) as connection:
            _finish_job(connection, job_id, finished, attempts, "failed", 0, message, files)

    def cancel_job(
        self,
        job_id: UUID,
        finished: datetime,
        attempts: int,
        message: str,
        files: Sequence[RawFile] = (),
    ) -> None:
        with transaction(self.database_path) as connection:
            _finish_job(connection, job_id, finished, attempts, "cancelled", 0, message, files)

    def query(
        self,
        window: TimeWindow,
        *,
        parameters: Sequence[str] | None = None,
        source: str | None = None,
        product_id: str | None = None,
        cadence_seconds: int | None = None,
        revisions: bool = False,
    ) -> pd.DataFrame:
        clauses = ["o.time_utc >= ?", "o.time_utc < ?"]
        values: list[object] = [window.start, window.end]
        if parameters is not None:
            clauses.append("o.parameter IN (SELECT unnest(?::VARCHAR[]))")
            values.append(list(parameters))
        for column, value in (
            ("source", source),
            ("product_id", product_id),
            ("cadence_seconds", cadence_seconds),
        ):
            if value is not None:
                clauses.append(f"o.{column} = ?")
                values.append(value)
        view = "observation_revisions" if revisions else "current_observations"
        condition = " AND ".join(clauses)
        with connect(self.database_path) as connection:
            return connection.execute(
                f"""
                SELECT o.*, r.source_url, r.relative_path AS raw_path, r.sha256
                FROM {view} o
                JOIN raw_files r USING (source_file_id)
                WHERE {condition}
                ORDER BY time_utc, source, product_id, cadence_seconds, parameter, revision_id
                """,
                values,
            ).fetchdf()

    def neighboring_time(
        self, product: Product, parameter: str, unit: str, boundary: datetime, *, before: bool
    ) -> datetime | None:
        """Nearest candidate beyond an interval, without materializing gaps in sparse archives."""
        aggregate, comparison = ("max", "<") if before else ("min", ">=")
        with connect(self.database_path) as connection:
            row = connection.execute(
                f"""
                SELECT {aggregate}(time_utc) FROM current_observations
                WHERE source = ? AND product_id = ? AND cadence_seconds = ?
                  AND parameter = ? AND unit = ? AND time_utc {comparison} ?
                  AND isfinite(value) AND quality_flag NOT IN ('missing','fill_value','suspect')
                """,
                [
                    product.source,
                    product.product_id,
                    product.cadence_seconds,
                    parameter,
                    unit,
                    boundary,
                ],
            ).fetchone()
        return row[0] if row else None

    def stored_ranges(self) -> pd.DataFrame:
        with connect(self.database_path) as connection:
            return connection.execute("""
                SELECT source, product_id, cadence_seconds, min(time_utc) AS first_utc,
                       max(time_utc) AS last_utc, count(*) AS rows,
                       count(value) AS nonnull_rows, max(last_seen_at_utc) AS updated_utc
                FROM current_observations GROUP BY source, product_id, cadence_seconds
                ORDER BY source, product_id, cadence_seconds
            """).fetchdf()

    def yearly_parameters(self) -> pd.DataFrame:
        """Summarize which parameters a product really stores in each UTC year."""
        with connect(self.database_path) as connection:
            return connection.execute("""
                SELECT source, product_id, cadence_seconds, parameter,
                       date_trunc('year', time_utc) AS period_start,
                       min(time_utc) AS first_utc, max(time_utc) AS last_utc,
                       count(*) AS rows, count(value) AS nonnull_rows
                FROM current_observations
                GROUP BY ALL
                ORDER BY source, product_id, parameter, period_start
            """).fetchdf()

    def daily_coverage(self) -> pd.DataFrame:
        """Count stored UTC timestamps per product and day for the coverage calendar."""
        with connect(self.database_path) as connection:
            return connection.execute("""
                SELECT source, product_id, cadence_seconds,
                       CAST(time_utc AT TIME ZONE 'UTC' AS DATE) AS day_utc,
                       count(DISTINCT time_utc) AS samples
                FROM current_observations
                GROUP BY ALL
                ORDER BY day_utc, source, product_id
            """).fetchdf()

    def download_jobs(
        self, *, limit: int = 200, status: str | None = None, job_id: UUID | None = None
    ) -> pd.DataFrame:
        if status is not None:
            status = DownloadStatus(status).value
        with connect(self.database_path) as connection:
            return connection.execute(
                """
                WITH recent AS (
                    SELECT * FROM download_jobs
                    WHERE (? IS NULL OR status = ?) AND (? IS NULL OR job_id = ?)
                    ORDER BY started_at_utc DESC LIMIT ?
                )
                SELECT j.*, f.role, r.relative_path, r.source_url, r.sha256
                FROM recent j
                LEFT JOIN download_job_files f USING (job_id)
                LEFT JOIN raw_files r USING (source_file_id)
                ORDER BY j.started_at_utc DESC, j.job_id, f.role
                """,
                [status, status, job_id, job_id, limit],
            ).fetchdf()
