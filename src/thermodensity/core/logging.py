"""UTC rotating logs scoped to the ThermoDensity package."""

import logging
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from thermodensity.core.config import LogLevel
from thermodensity.core.exceptions import StorageError


def _is_download_record(record: logging.LogRecord) -> bool:
    return record.name.startswith("thermodensity.data.providers.") or record.name in (
        "thermodensity.data.providers",
        "thermodensity.data.synchronization",
    )


def configure_logging(log_dir: Path, level: LogLevel) -> None:
    formatter = logging.Formatter(
        "%(asctime)sZ %(levelname)s %(name)s task_id=%(task_id)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
        defaults={"task_id": "-"},
    )
    formatter.converter = time.gmtime

    handlers: list[RotatingFileHandler] = []
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        for filename, threshold, namespace in (
            ("app.log", level, None),
            ("download.log", level, None),
            ("model.log", level, "thermodensity.models"),
            ("error.log", "ERROR", None),
        ):
            handler = RotatingFileHandler(
                log_dir / filename, encoding="utf-8", maxBytes=5 * 1024 * 1024, backupCount=3
            )
            handlers.append(handler)
            handler.setLevel(threshold)
            handler.setFormatter(formatter)
            if filename == "download.log":
                handler.addFilter(_is_download_record)
            if namespace is not None:
                handler.addFilter(logging.Filter(namespace))
    except OSError as error:
        for handler in handlers:
            handler.close()
        raise StorageError(
            "Cannot open application logs. Check the data root permissions."
        ) from error

    package_logger = logging.getLogger("thermodensity")
    for previous_handler in package_logger.handlers[:]:
        package_logger.removeHandler(previous_handler)
        previous_handler.close()
    for handler in handlers:
        package_logger.addHandler(handler)
    package_logger.setLevel(level)
    package_logger.propagate = False
