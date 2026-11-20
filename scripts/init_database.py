"""Initialize the configured DuckDB database without launching Qt."""

import logging
import sys

from thermodensity.app.bootstrap import initialize_application
from thermodensity.core.exceptions import ThermoDensityError
from thermodensity.data.database.schema import initialize_database

logger = logging.getLogger("thermodensity.database.init")


def main() -> int:
    try:
        settings = initialize_application()
    except ThermoDensityError as error:
        print(error, file=sys.stderr)
        return 1

    try:
        initialize_database(settings.database_path)
    except ThermoDensityError as error:
        logger.exception("Database initialization failed")
        print(error, file=sys.stderr)
        return 1

    logger.info("DuckDB schema initialized")
    print(f"DuckDB ready at {settings.database_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
