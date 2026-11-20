import logging
from pathlib import Path

import pytest

from thermodensity.core.exceptions import StorageError
from thermodensity.core.logging import configure_logging


def test_log_open_failure_leaves_existing_logger_configuration(tmp_path: Path) -> None:
    (tmp_path / "download.log").mkdir()
    logger = logging.getLogger("thermodensity")
    handlers = logger.handlers[:]

    with pytest.raises(StorageError, match="Cannot open application logs"):
        configure_logging(tmp_path, "INFO")

    assert logger.handlers == handlers


def test_logs_route_with_utc_context_and_no_duplicates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package_logger = logging.getLogger("thermodensity")
    monkeypatch.setattr(package_logger, "handlers", [])
    monkeypatch.setattr(package_logger, "level", logging.NOTSET)
    monkeypatch.setattr(package_logger, "propagate", True)
    try:
        configure_logging(tmp_path, "INFO")
        configure_logging(tmp_path, "INFO")
        logger = logging.getLogger("thermodensity.app.main")
        logger.debug("filtered debug")
        logger.info("startup check")
        logging.getLogger("thermodensity.data.providers.omni").info(
            "provider check", extra={"task_id": "job-1"}
        )
        try:
            raise RuntimeError("local test failure")
        except RuntimeError:
            logging.getLogger("thermodensity.models.example").exception("model check")

        app_log = (tmp_path / "app.log").read_text()
        download_log = (tmp_path / "download.log").read_text()
        model_log = (tmp_path / "model.log").read_text()
        error_log = (tmp_path / "error.log").read_text()
        assert app_log.count("startup check") == 1
        assert "Z INFO thermodensity.app.main task_id=- startup check" in app_log
        assert "filtered debug" not in app_log
        assert "task_id=job-1 provider check" in download_log
        assert "startup check" not in download_log
        assert "model check" in model_log
        assert "provider check" not in model_log
        assert "Traceback" in error_log
        assert "RuntimeError: local test failure" in error_log
        assert "startup check" not in error_log
    finally:
        for handler in package_logger.handlers[:]:
            package_logger.removeHandler(handler)
            handler.close()
