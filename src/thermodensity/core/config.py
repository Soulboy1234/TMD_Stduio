"""Validated environment settings and paths for local application data."""

from pathlib import Path
from typing import Literal

from pydantic import ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from thermodensity.core.exceptions import ConfigurationError

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="THERMODENSITY_", env_ignore_empty=True)

    data_root: Path = Path("data")
    log_level: LogLevel = "INFO"

    @field_validator("data_root")
    @classmethod
    def resolve_data_root(cls, path: Path) -> Path:
        return path.expanduser().resolve()

    @property
    def database_path(self) -> Path:
        return self.data_root / "db" / "thermodensity.duckdb"

    @property
    def log_dir(self) -> Path:
        return self.data_root / "logs"


def load_settings() -> AppSettings:
    try:
        return AppSettings()
    except (ValidationError, OSError, RuntimeError) as error:
        raise ConfigurationError(
            "Check THERMODENSITY_DATA_ROOT and THERMODENSITY_LOG_LEVEL "
            "(DEBUG, INFO, WARNING or ERROR)."
        ) from error
