"""Validated environment settings and paths for local application data."""

from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from thermodensity.core.exceptions import ConfigurationError

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="THERMODENSITY_", env_ignore_empty=True)

    data_root: Path = Path("data")
    log_level: LogLevel = "INFO"
    sync_timeout_seconds: float = Field(default=25, gt=0)
    sync_connect_timeout_seconds: float = Field(default=6, gt=0, allow_inf_nan=False)
    sync_archive_fallback: bool = True
    sync_max_attempts: int = Field(default=3, ge=1, le=10)
    sync_retry_backoff_seconds: float = Field(default=1, ge=0, le=60)
    sync_min_request_interval_seconds: float = Field(default=0.3, ge=0, le=60)
    sync_refresh_recent_days: int = Field(default=30, ge=0)
    sync_refresh_after_hours: float = Field(default=24, gt=0)
    sync_max_response_bytes: int = Field(default=16 * 1024 * 1024, ge=1)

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
    except ValidationError as error:
        fields = ", ".join(
            "THERMODENSITY_" + str(item["loc"][0]).upper() for item in error.errors() if item["loc"]
        )
        raise ConfigurationError(f"Check the environment settings: {fields}.") from error
    except (OSError, RuntimeError) as error:
        raise ConfigurationError(
            "Check THERMODENSITY_DATA_ROOT and THERMODENSITY_LOG_LEVEL "
            "(DEBUG, INFO, WARNING or ERROR)."
        ) from error
