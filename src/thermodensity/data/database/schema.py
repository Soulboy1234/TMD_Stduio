"""Initialize the empty application schema in the local DuckDB file."""

from pathlib import Path

import duckdb

from thermodensity.core.exceptions import StorageError


def initialize_database(database_path: Path) -> None:
    try:
        database_path.parent.mkdir(parents=True, exist_ok=True)
        with duckdb.connect(str(database_path), config={"TimeZone": "UTC"}) as connection:
            connection.execute("CREATE SCHEMA IF NOT EXISTS thermodensity")
    except (OSError, duckdb.Error) as error:
        raise StorageError(
            "Cannot initialize the DuckDB database. Check the file and directory permissions."
        ) from error
