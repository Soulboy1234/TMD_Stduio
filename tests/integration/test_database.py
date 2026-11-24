from pathlib import Path

import duckdb
import pytest

from thermodensity.core.exceptions import StorageError
from thermodensity.data.database.migrations import MIGRATIONS
from thermodensity.data.database.schema import initialize_database


def test_migration_from_phase_zero_persists_and_is_repeatable(tmp_path: Path) -> None:
    path = tmp_path / "db" / "thermodensity.duckdb"

    path.parent.mkdir()
    with duckdb.connect(str(path)) as connection:
        connection.execute("CREATE SCHEMA thermodensity")
        connection.execute("SET schema = 'thermodensity'")
        connection.execute("CREATE TABLE user_data AS SELECT 42 AS value")

    initialize_database(path)
    initialize_database(path)

    with duckdb.connect(str(path), read_only=True) as connection:
        assert connection.execute(
            "SELECT schema_name FROM information_schema.schemata "
            "WHERE schema_name = 'thermodensity'"
        ).fetchall() == [("thermodensity",)]
        assert connection.execute(
            "SELECT version FROM thermodensity.thermodensity.schema_migrations"
        ).fetchall() == [(version,) for version in range(1, len(MIGRATIONS) + 1)]
        assert connection.execute(
            "SELECT value FROM thermodensity.thermodensity.user_data"
        ).fetchall() == [(42,)]
        objects = connection.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'thermodensity'"
        ).fetchall()
        assert {name for (name,) in objects} >= {
            "omni_observations",
            "space_weather_indices",
            "dataset_coverage",
            "download_jobs",
            "model_runs",
            "model_run_inputs",
            "app_settings",
            "raw_files",
        }


def test_initialization_preserves_existing_contents(tmp_path: Path) -> None:
    path = tmp_path / "existing.duckdb"
    with duckdb.connect(str(path)) as connection:
        connection.execute("CREATE TABLE local_settings (value INTEGER)")
        connection.execute("INSERT INTO local_settings VALUES (42)")

    initialize_database(path)

    with duckdb.connect(str(path), read_only=True) as connection:
        assert connection.execute("SELECT value FROM local_settings").fetchall() == [(42,)]


def test_invalid_database_is_reported_and_preserved(tmp_path: Path) -> None:
    path = tmp_path / "invalid.duckdb"
    original = b"local file that is not a DuckDB database"
    path.write_bytes(original)

    with pytest.raises(StorageError, match="DuckDB"):
        initialize_database(path)

    assert path.read_bytes() == original
