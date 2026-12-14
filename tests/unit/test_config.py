from datetime import timedelta
from pathlib import Path

import pytest

from thermodensity.core.config import AppSettings, load_settings
from thermodensity.core.exceptions import ConfigurationError
from thermodensity.data.synchronization import SyncPolicy, sync_policy


def test_default_paths_and_log_level(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("THERMODENSITY_DATA_ROOT", raising=False)
    monkeypatch.delenv("THERMODENSITY_LOG_LEVEL", raising=False)

    settings = load_settings()

    assert settings.data_root == tmp_path.resolve() / "data"
    assert settings.database_path == settings.data_root / "db" / "thermodensity.duckdb"
    assert settings.log_dir == settings.data_root / "logs"
    assert settings.log_level == "INFO"


def test_environment_overrides(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("THERMODENSITY_DATA_ROOT", "workspace")
    monkeypatch.setenv("THERMODENSITY_LOG_LEVEL", "DEBUG")

    settings = load_settings()

    assert settings.data_root == tmp_path.resolve() / "workspace"
    assert settings.log_level == "DEBUG"


def test_invalid_log_level_has_actionable_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THERMODENSITY_LOG_LEVEL", "INVALID")

    with pytest.raises(ConfigurationError, match="THERMODENSITY_LOG_LEVEL"):
        load_settings()


def test_sync_policy_preserves_limits_and_refresh_units() -> None:
    settings = AppSettings(
        sync_max_attempts=2,
        sync_retry_backoff_seconds=0.5,
        sync_min_request_interval_seconds=0.2,
        sync_max_response_bytes=1024,
        sync_refresh_recent_days=7,
        sync_refresh_after_hours=1.5,
    )
    assert sync_policy(settings) == SyncPolicy(
        max_attempts=2,
        retry_backoff=0.5,
        min_request_interval=0.2,
        max_response_bytes=1024,
        refresh_recent=timedelta(days=7),
        refresh_after=timedelta(minutes=90),
    )
