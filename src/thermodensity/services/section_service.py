"""Background-ready orchestration for fixed-longitude and fixed-latitude sections."""

from collections.abc import Callable, Sequence
from threading import Event

from thermodensity.core.schemas import DensityField
from thermodensity.core.section import SectionTimeSeriesRequest
from thermodensity.services.model_service import ModelService
from thermodensity.services.time_series_service import (
    ManualDriversByModel,
    create_series_task,
)
from thermodensity.workers.compute_worker import Progress, SimulationTask


class SectionService:
    def __init__(self, models: ModelService) -> None:
        self.models = models

    def create_task(
        self,
        requests: Sequence[SectionTimeSeriesRequest],
        manual_drivers: ManualDriversByModel | None = None,
        *,
        progress: Callable[[Progress], None] | None = None,
        cancellation: Event | None = None,
    ) -> SimulationTask:
        return create_series_task(
            self.models,
            requests,
            manual_drivers,
            progress=progress,
            cancellation=cancellation,
        )

    def run(
        self,
        requests: Sequence[SectionTimeSeriesRequest],
        manual_drivers: ManualDriversByModel | None = None,
        *,
        progress: Callable[[Progress], None] | None = None,
    ) -> tuple[DensityField, ...]:
        return self.create_task(requests, manual_drivers, progress=progress).run()
