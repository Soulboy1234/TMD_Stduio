"""Represent coverage as disjoint half-open intervals, without synthesizing samples."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from thermodensity.data.types import Product, TimeWindow


class CoverageState(StrEnum):
    AVAILABLE = "available"
    MISSING = "missing"
    STALE = "stale"


@dataclass(frozen=True)
class CoverageSpan:
    parameter: str
    window: TimeWindow
    state: CoverageState
    last_success_at_utc: datetime | None = None
    archived_fill: bool = False


@dataclass(frozen=True)
class CoverageReport:
    product: Product
    window: TimeWindow
    parameters: tuple[str, ...]
    checked_at_utc: datetime
    spans: tuple[CoverageSpan, ...]

    @property
    def missing(self) -> dict[str, tuple[TimeWindow, ...]]:
        return self._windows(CoverageState.MISSING)

    @property
    def stale(self) -> dict[str, tuple[TimeWindow, ...]]:
        return self._windows(CoverageState.STALE)

    @property
    def complete(self) -> bool:
        return all(span.state != CoverageState.MISSING for span in self.spans)

    def _windows(self, state: CoverageState) -> dict[str, tuple[TimeWindow, ...]]:
        return {
            parameter: merge_windows(
                span.window
                for span in self.spans
                if span.parameter == parameter and span.state == state
            )
            for parameter in self.parameters
        }


def merge_windows(windows: Iterable[TimeWindow]) -> tuple[TimeWindow, ...]:
    result: list[TimeWindow] = []
    for window in sorted(windows):
        if result and window.start <= result[-1].end:
            previous = result.pop()
            window = TimeWindow(previous.start, max(previous.end, window.end))
        result.append(window)
    return tuple(result)
