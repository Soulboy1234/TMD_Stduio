from pathlib import Path

import pytest

from thermodensity.core.config import load_settings
from thermodensity.core.exceptions import ConfigurationError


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
