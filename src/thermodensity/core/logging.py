"""UTC rotating logs scoped to the ThermoDensity package."""

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import RLock

from thermodensity.core.config import LogLevel
from thermodensity.core.exceptions import StorageError

_active_workspace: ContextVar[Path | None] = ContextVar("thermodensity_log_workspace", default=None)
_registry_lock = RLock()
_default_workspace: Path | None = None


@dataclass
class _HandlerSet:
    handlers: tuple[RotatingFileHandler, ...]
    references: int = 1


_handler_sets: dict[Path, _HandlerSet] = {}


class _WorkspaceFilter(logging.Filter):
    def __init__(self, workspace: Path) -> None:
        super().__init__()
        self.workspace = workspace

    def filter(self, record: logging.LogRecord) -> bool:
        selected = _active_workspace.get()
        return selected == self.workspace or (
            selected is None and self.workspace == _default_workspace
        )


@dataclass
class WorkspaceLogging:
    log_dir: Path
    _closed: bool = False

    @contextmanager
    def activate(self) -> Iterator[None]:
        token = _active_workspace.set(self.log_dir)
        try:
            yield
        finally:
            _active_workspace.reset(token)

    def close(self) -> None:
        global _default_workspace
        with _registry_lock:
            if self._closed:
                return
            self._closed = True
            registered = _handler_sets.get(self.log_dir)
            if registered is None:
                return
            registered.references -= 1
            if registered.references:
                return
            package_logger = logging.getLogger("thermodensity")
            for handler in registered.handlers:
                package_logger.removeHandler(handler)
                handler.close()
            del _handler_sets[self.log_dir]
            if _default_workspace == self.log_dir:
                _default_workspace = next(reversed(_handler_sets), None)


def _is_download_record(record: logging.LogRecord) -> bool:
    return record.name.startswith("thermodensity.data.providers.") or record.name in (
        "thermodensity.data.providers",
        "thermodensity.data.synchronization",
    )


def _is_model_record(record: logging.LogRecord) -> bool:
    return record.name.startswith("thermodensity.models.") or record.name in (
        "thermodensity.models",
        "thermodensity.services.model_service",
        "thermodensity.services.simulation_service",
        "thermodensity.compute.cache",
        "thermodensity.workers.compute_worker",
    )


def configure_logging(log_dir: Path, level: LogLevel) -> WorkspaceLogging:
    global _default_workspace
    log_dir = log_dir.resolve()
    with _registry_lock:
        if registered := _handler_sets.get(log_dir):
            registered.references += 1
            for handler in registered.handlers:
                threshold = "ERROR" if Path(handler.baseFilename).name == "error.log" else level
                handler.setLevel(threshold)
            _default_workspace = log_dir
            return WorkspaceLogging(log_dir)
    formatter = logging.Formatter(
        "%(asctime)sZ %(levelname)s %(name)s task_id=%(task_id)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
        defaults={"task_id": "-"},
    )
    formatter.converter = time.gmtime

    handlers: list[RotatingFileHandler] = []
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        for filename, threshold in (
            ("app.log", level),
            ("download.log", level),
            ("model.log", level),
            ("error.log", "ERROR"),
        ):
            handler = RotatingFileHandler(
                log_dir / filename, encoding="utf-8", maxBytes=5 * 1024 * 1024, backupCount=3
            )
            handlers.append(handler)
            handler.setLevel(threshold)
            handler.setFormatter(formatter)
            handler.addFilter(_WorkspaceFilter(log_dir))
            if filename == "download.log":
                handler.addFilter(_is_download_record)
            if filename == "model.log":
                handler.addFilter(_is_model_record)
    except OSError as error:
        for handler in handlers:
            handler.close()
        raise StorageError(
            "Cannot open application logs. Check the data root permissions."
        ) from error

    with _registry_lock:
        package_logger = logging.getLogger("thermodensity")
        for handler in handlers:
            package_logger.addHandler(handler)
        _handler_sets[log_dir] = _HandlerSet(tuple(handlers))
        _default_workspace = log_dir
        package_logger.setLevel(
            min(package_logger.level or logging.CRITICAL, logging._nameToLevel[level])
        )
        package_logger.propagate = False
    return WorkspaceLogging(log_dir)
