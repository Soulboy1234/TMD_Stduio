import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest

from thermodensity.core.exceptions import StorageError
from thermodensity.core.logging import configure_logging
from thermodensity.core.schemas import DensityField, DriverMode, SimulationRequest
from thermodensity.models.base import ModelMetadata, ValidationReport
from thermodensity.models.registry import ModelRegistry
from thermodensity.services.model_service import ModelService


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
        first = configure_logging(tmp_path, "INFO")
        second = configure_logging(tmp_path, "INFO")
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
        second.close()
        first.close()


class _LogAdapter:
    def get_metadata(self):
        return ModelMetadata(
            "fixture",
            "Fixture",
            "1",
            None,
            "synthetic",
            "synthetic",
            (0, 1000),
            (),
            frozenset({DriverMode.MANUAL}),
        )

    def validate_inputs(self, request, drivers):
        return ValidationReport()

    def calculate(self, request, drivers):
        return DensityField(request, "1", 1e-12)


def test_model_services_keep_logs_in_their_own_workspace(tmp_path: Path) -> None:
    request = SimulationRequest(
        model="fixture",
        time=datetime(2025, 1, 1, tzinfo=UTC),
        altitude_km=400,
        latitude=0,
        longitude=0,
        driver_mode="manual",
    )
    a = ModelService.from_config(data_root=tmp_path / "A")
    b = ModelService.from_config(data_root=tmp_path / "B")
    a.registry = ModelRegistry([_LogAdapter()])
    b.registry = ModelRegistry([_LogAdapter()])
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            a_field, b_field = [
                future.result()
                for future in (
                    executor.submit(a.run, request, {}),
                    executor.submit(b.run, request, {}),
                )
            ]
        a_log = (tmp_path / "A/logs/model.log").read_text()
        b_log = (tmp_path / "B/logs/model.log").read_text()
        assert a_field.run_id in a_log and b_field.run_id not in a_log
        assert b_field.run_id in b_log and a_field.run_id not in b_log

        broken = tmp_path / "broken/logs/download.log"
        broken.mkdir(parents=True)
        with pytest.raises(StorageError, match="Cannot open application logs"):
            ModelService.from_config(data_root=tmp_path / "broken")
        after_failure = a.run(request, {})
        assert after_failure.run_id in (tmp_path / "A/logs/model.log").read_text()

        repeated = ModelService.from_config(data_root=tmp_path / "A")
        repeated.registry = ModelRegistry([_LogAdapter()])
        a.close()
        final = repeated.run(request, {})
        assert final.run_id in (tmp_path / "A/logs/model.log").read_text()
        repeated.close()
        a = repeated
    finally:
        a.close()
        b.close()
