"""Cooperative progress reporting for desktop calls through synchronous providers."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from threading import Event

from thermodensity.core.exceptions import SimulationCancelled


@dataclass(frozen=True)
class OperationContext:
    report: Callable[[object], None]
    cancelled: Event

    def checkpoint(self) -> None:
        if self.cancelled.is_set():
            raise SimulationCancelled("操作已取消")


_active: ContextVar[OperationContext | None] = ContextVar("operation_context", default=None)


def _ignore_progress(message: object) -> None:
    pass


@contextmanager
def operation_context(report: Callable[[object], None] | None, cancelled: Event) -> Iterator[None]:
    parent = _active.get()
    if report is None:
        report = parent.report if parent else _ignore_progress
    token = _active.set(OperationContext(report, cancelled))
    try:
        yield
    finally:
        _active.reset(token)


def checkpoint() -> None:
    if context := _active.get():
        context.checkpoint()


def report_operation(message: str) -> None:
    if context := _active.get():
        context.report(message)


def wait_before_retry(seconds: float, sleep: Callable[[float], None]) -> None:
    if context := _active.get():
        context.cancelled.wait(seconds)
        context.checkpoint()
    else:
        sleep(seconds)
