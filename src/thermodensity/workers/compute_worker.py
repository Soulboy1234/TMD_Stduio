"""Single-use simulation task for the command line and background console jobs."""

import logging
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass
from threading import Event, Lock
from typing import Literal
from uuid import uuid4

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.core.operation import operation_context
from thermodensity.core.schemas import DensityField, DriverTrace

logger = logging.getLogger(__name__)

Stage = Literal[
    "pending",
    "resolving_drivers",
    "checking_cache",
    "computing",
    "publishing",
    "cache_hit",
    "model_completed",
    "checking_database",
    "synchronizing",
    "completed",
    "cancelled",
    "failed",
]


@dataclass(frozen=True)
class Progress:
    stage: Stage
    completed: int
    total: int
    model: str | None = None
    run_id: str | None = None


class SimulationTask:
    def __init__(
        self,
        total: int,
        execute: Callable[["SimulationTask"], tuple[DensityField, ...]],
        progress: Callable[[Progress], None] | None,
        cancellation: Event | None = None,
    ) -> None:
        self.task_id = str(uuid4())
        self._cancelled = cancellation if cancellation is not None else Event()
        self._lock = Lock()
        self._snapshot = Progress("pending", 0, total)
        self._completed_fields: list[DensityField] = []
        self._driver_traces: list[DriverTrace] = []
        self._execute = execute
        self._progress = progress
        self._future: Future[tuple[DensityField, ...]] = Future()

    @property
    def snapshot(self) -> Progress:
        with self._lock:
            return self._snapshot

    def report(
        self, stage: Stage, completed: int, model: str | None = None, run_id: str | None = None
    ) -> None:
        with self._lock:
            self._snapshot = current = Progress(
                stage, completed, self._snapshot.total, model, run_id
            )
        if self._progress is not None:
            try:
                self._progress(current)
            except Exception:
                logger.exception("Progress listener failed", extra={"task_id": self.task_id})

    @property
    def completed_fields(self) -> tuple[DensityField, ...]:
        with self._lock:
            return tuple(self._completed_fields)

    def add_field(self, field: DensityField) -> None:
        with self._lock:
            self._completed_fields.append(field)

    @property
    def driver_traces(self) -> tuple[DriverTrace, ...]:
        """Drivers exactly as each completed model received them."""
        with self._lock:
            return tuple(self._driver_traces)

    def add_driver_traces(self, traces: tuple[DriverTrace, ...]) -> None:
        with self._lock:
            self._driver_traces.extend(traces)

    def cancel(self) -> None:
        self._cancelled.set()

    def check_cancelled(self) -> None:
        if self._cancelled.is_set():
            raise SimulationCancelled("Simulation cancelled")

    def run(self) -> tuple[DensityField, ...]:
        # Requesting cancellation does not cancel the Future. The worker must persist the outcome.
        self._future.set_running_or_notify_cancel()
        try:
            with operation_context(None, self._cancelled):
                result = self._execute(self)
        except BaseException as error:
            error.add_note(f"ThermoDensity task_id={self.task_id}")
            logger.log(
                logging.INFO
                if isinstance(error, (SimulationCancelled, KeyboardInterrupt))
                else logging.ERROR,
                "Simulation task stopped: %s",
                error,
                extra={"task_id": self.task_id},
            )
            current = self.snapshot
            stage: Stage = (
                "cancelled"
                if isinstance(error, (SimulationCancelled, KeyboardInterrupt))
                else "failed"
            )
            try:
                self.report(stage, current.completed, current.model, current.run_id)
            finally:
                self._future.set_exception(error)
            raise
        self._future.set_result(result)
        return result

    def result(self, timeout: float | None = None) -> tuple[DensityField, ...]:
        return self._future.result(timeout)

    def exception(self, timeout: float | None = None) -> BaseException | None:
        return self._future.exception(timeout)
