"""Prepare the application's local runtime and diagnostics."""

import logging

from thermodensity.core.config import AppSettings, load_settings
from thermodensity.core.exceptions import StorageError
from thermodensity.core.logging import configure_logging

logger = logging.getLogger(__name__)


def initialize_application() -> AppSettings:
    settings = load_settings()
    configure_logging(settings.log_dir, settings.log_level)
    prepare_directories(settings)
    return settings


def prepare_directories(settings: AppSettings) -> None:
    try:
        for directory in ("raw", "processed", "db", "cache", "exports"):
            (settings.data_root / directory).mkdir(parents=True, exist_ok=True)
    except OSError as error:
        logger.exception("Failed to prepare local data directories")
        raise StorageError(
            "Cannot prepare local data directories. Check the data root and its permissions."
        ) from error
