"""Read file references and migration state from a consistent DuckDB connection."""

import json
from collections.abc import Iterator
from dataclasses import dataclass

import duckdb

from thermodensity.core.exceptions import StorageError
from thermodensity.data.database.migrations import MIGRATIONS


@dataclass(frozen=True)
class StoredFile:
    path: str
    sha256: str | None
    role: str


def schema_version(connection: duckdb.DuckDBPyConnection) -> int:
    versions = [
        row[0]
        for row in connection.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall()
    ]
    if (
        not versions
        or versions != list(range(1, len(versions) + 1))
        or len(versions) > len(MIGRATIONS)
    ):
        raise StorageError(f"Unsupported DuckDB migration history: {versions}")
    return len(versions)


def file_references(connection: duckdb.DuckDBPyConnection, version: int) -> Iterator[StoredFile]:
    for path, digest in connection.execute(
        "SELECT relative_path, sha256 FROM raw_files"
    ).fetchall():
        yield StoredFile(path, digest, "raw_response")
    if version >= 2:
        for (encoded,) in connection.execute("""
            SELECT DISTINCT source_records FROM model_run_inputs WHERE source_records IS NOT NULL
        """).fetchall():
            for record in json.loads(encoded):
                if path := record.get("source_file"):
                    yield StoredFile(path, record.get("file_hash"), "model_driver")
    if version >= 3:
        availability = "AND output_availability = 'available'" if version >= 5 else ""
        for path, digest in connection.execute(f"""
            SELECT DISTINCT output_path, output_sha256 FROM model_runs
            WHERE output_path IS NOT NULL AND status IN ('success', 'cache_hit')
            {availability}
        """).fetchall():
            yield StoredFile(path, digest, "grid_cache")
        for path, digest in connection.execute("""
            SELECT DISTINCT path, sha256 FROM model_run_artifacts
        """).fetchall():
            yield StoredFile(path, digest, "export")
