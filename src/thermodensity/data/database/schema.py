"""Create or migrate the local DuckDB schema without replacing user data."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import duckdb

from thermodensity.core.exceptions import StorageError
from thermodensity.core.workspace_lock import database_root, workspace_lock
from thermodensity.data.database.migrations import MIGRATIONS


@contextmanager
def connect(
    database_path: Path, *, select_schema: bool = True
) -> Iterator[duckdb.DuckDBPyConnection]:
    try:
        with (
            workspace_lock(database_root(database_path)),
            duckdb.connect(str(database_path), config={"TimeZone": "UTC"}) as connection,
        ):
            if select_schema:
                connection.execute("SET schema = 'thermodensity'")
            yield connection
    except (OSError, duckdb.Error) as error:
        raise StorageError(f"DuckDB operation failed: {error}") from error


@contextmanager
def transaction(
    database_path: Path, *, select_schema: bool = True
) -> Iterator[duckdb.DuckDBPyConnection]:
    with connect(database_path, select_schema=select_schema) as connection:
        connection.begin()
        try:
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise


def initialize_database(database_path: Path) -> None:
    try:
        database_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise StorageError(f"Cannot create the DuckDB directory: {error}") from error

    with (
        workspace_lock(database_root(database_path)) as first,
        transaction(database_path, select_schema=False) as connection,
    ):
        connection.execute("CREATE SCHEMA IF NOT EXISTS thermodensity")
        connection.execute("SET schema = 'thermodensity'")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY, applied_at_utc TIMESTAMPTZ NOT NULL
            )
        """)
        versions = tuple(
            row[0]
            for row in connection.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            ).fetchall()
        )
        if versions != tuple(range(1, len(versions) + 1)) or len(versions) > len(MIGRATIONS):
            raise StorageError(f"Unsupported DuckDB migration history: {versions}")
        for version, sql in enumerate(MIGRATIONS, start=1):
            if version > len(versions):
                connection.execute(sql)
                connection.execute(
                    "INSERT INTO schema_migrations VALUES (?, current_timestamp)",
                    [version],
                )

        if first:
            connection.execute("""
                UPDATE download_jobs SET status = 'interrupted',
                    finished_at_utc = current_timestamp,
                    error_message = 'Process ended before download reached a terminal state'
                WHERE status = 'running'
            """)
