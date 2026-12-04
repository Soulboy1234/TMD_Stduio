"""Background-ready orchestration for density series over explicit UTC axes."""

from collections.abc import Callable, Mapping, Sequence
from threading import Event
from typing import Protocol

from thermodensity.core.schemas import DensityField, SimulationRequest
from thermodensity.core.time_series import PointTimeSeriesRequest
from thermodensity.models.base import driver_traces
from thermodensity.models.drivers.manual import ManualValue, snapshot_manual_value
from thermodensity.services.model_service import ModelService
from thermodensity.workers.compute_worker import Progress, SimulationTask

ManualDriversByModel = Mapping[str, Mapping[str, ManualValue]]


class SeriesRequest(Protocol):
    """A request that turns one explicit UTC axis into a broadcast simulation."""

    @property
    def model(self) -> str: ...

    @property
    def sample_count(self) -> int: ...

    def sampling_request(self) -> SimulationRequest: ...


def create_series_task(
    models: ModelService,
    requests: Sequence[SeriesRequest],
    manual_drivers: ManualDriversByModel | None = None,
    *,
    progress: Callable[[Progress], None] | None = None,
    cancellation: Event | None = None,
) -> SimulationTask:
    """Run one broadcast request per model without caching or grid assumptions."""
    jobs = tuple(requests)
    if not jobs or len({job.model for job in jobs}) != len(jobs):
        raise ValueError("A task requires at least one request and unique model IDs")
    supplied = {
        model: {name: snapshot_manual_value(value) for name, value in inputs.items()}
        for model, inputs in (manual_drivers or {}).items()
    }
    if supplied.keys() - {job.model for job in jobs}:
        raise ValueError("Manual driver inputs include a model outside this task")

    def execute(task: SimulationTask) -> tuple[DensityField, ...]:
        completed = 0
        for job in jobs:
            task.check_cancelled()
            task.report("resolving_drivers", completed, job.model)
            request = job.sampling_request()
            field, drivers = models.run_with_drivers(request, supplied.get(job.model))
            task.add_driver_traces(driver_traces(job.model, request, drivers))
            completed += job.sample_count
            task.add_field(field)
            task.report("model_completed", completed, job.model, field.run_id)
            task.check_cancelled()
        task.report("completed", completed)
        return task.completed_fields

    return SimulationTask(sum(job.sample_count for job in jobs), execute, progress, cancellation)


class TimeSeriesService:
    def __init__(self, models: ModelService) -> None:
        self.models = models

    def create_task(
        self,
        requests: Sequence[PointTimeSeriesRequest],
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
        requests: Sequence[PointTimeSeriesRequest],
        manual_drivers: ManualDriversByModel | None = None,
        *,
        progress: Callable[[Progress], None] | None = None,
    ) -> tuple[DensityField, ...]:
        return self.create_task(requests, manual_drivers, progress=progress).run()
