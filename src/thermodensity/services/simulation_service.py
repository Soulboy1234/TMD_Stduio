"""Global simulation orchestration shared by the CLI and desktop workers."""

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from threading import Event
from time import perf_counter
from typing import Any
from uuid import uuid4

from thermodensity import __version__
from thermodensity.compute.cache import CacheEntry, GridCache, cache_key
from thermodensity.compute.grid_runner import run_grid
from thermodensity.core.config import load_settings
from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.core.grid import GridRequest
from thermodensity.core.schemas import DensityField, DriverMode, ManualCSVSource, SimulationRequest
from thermodensity.core.workspace_lock import database_root, workspace_lock
from thermodensity.data.repositories.model_runs import GridRunRecord
from thermodensity.models.base import DensityModel, ModelMetadata, ResolvedDrivers
from thermodensity.models.drivers.manual import ManualValue, snapshot_manual_value
from thermodensity.services.model_service import ModelService, _git_commit
from thermodensity.workers.compute_worker import Progress, SimulationTask, Stage

logger = logging.getLogger(__name__)
ManualDriversByModel = Mapping[str, Mapping[str, ManualValue]]


def _code_hash() -> str:
    package = Path(__file__).resolve().parents[1]
    paths = [
        *(package / "core").glob("*.py"),
        *(package / "models").rglob("*.py"),
        package / "compute" / "grid_runner.py",
        package / "services" / "model_service.py",
        Path(__file__).resolve(),
    ]
    digest = sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(package).as_posix().encode())
        digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _engine_metadata(model: ModelMetadata, revision: str | None) -> dict[str, Any]:
    dependencies = {
        "nrlmsis21": ("pymsis",),
        "jb2008": ("pyatmos", "pyerfa", "numba", "llvmlite"),
    }.get(model.model_id, ())
    return {
        "software_version": __version__,
        "git_commit": revision,
        "calculation_code_sha256": _code_hash(),
        "model_id": model.model_id,
        "model_name": model.model_name,
        "model_version": model.model_version,
        "package_name": model.package_name,
        "package_version": model.package_version,
        "dependency_versions": {name: version(name) for name in ("numpy", *dependencies)},
        "code_source": model.source_code,
        "reference": model.reference,
        "model_status": model.status,
        "license_status": model.license_status,
        "validation_status": model.validation_status,
    }


class SimulationService:
    def __init__(self, models: ModelService, data_root: Path) -> None:
        self.models = models
        self.history = models.history
        self.cache = GridCache(data_root / "cache" / "model_results")

    @classmethod
    def from_config(cls, *, data_root: Path | None = None) -> "SimulationService":
        root = data_root if data_root is not None else load_settings().data_root
        return cls(ModelService.from_config(data_root=root), root)

    def create_task(
        self,
        requests: Sequence[GridRequest],
        manual_drivers: ManualDriversByModel | None = None,
        *,
        progress: Callable[[Progress], None] | None = None,
        parents: Mapping[str, str] | None = None,
        cancellation: Event | None = None,
    ) -> SimulationTask:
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
            with (
                self.models.logging_context(),
                workspace_lock(
                    database_root(self.history.database_path), waiting=task.check_cancelled
                ),
            ):
                self.cache.discard_staging()
                completed = 0
                for job in jobs:
                    field = self._run_model(
                        job,
                        supplied.get(job.model),
                        task,
                        completed,
                        (parents or {}).get(job.model),
                    )
                    completed += job.grid.size
                    task.add_field(field)
                    task.report("model_completed", completed, job.model, field.run_id)
                task.report("completed", completed)
                return task.completed_fields

        return SimulationTask(sum(job.grid.size for job in jobs), execute, progress, cancellation)

    def run(
        self,
        requests: Sequence[GridRequest],
        manual_drivers: ManualDriversByModel | None = None,
        *,
        progress: Callable[[Progress], None] | None = None,
    ) -> tuple[DensityField, ...]:
        return self.create_task(requests, manual_drivers, progress=progress).run()

    def _run_model(
        self,
        request: GridRequest,
        supplied: Mapping[str, ManualValue] | None,
        task: SimulationTask,
        offset: int,
        parent: str | None,
    ) -> DensityField:
        adapter = self.models.registry.get(request.model)
        metadata = adapter.get_metadata()
        run_id = str(uuid4())
        revision = _git_commit()
        started = datetime.now(UTC)
        start = perf_counter()
        point = request.point_request()
        drivers: ResolvedDrivers | None = None
        warnings: tuple[str, ...] = ()
        key: str | None = None
        engine: dict[str, Any] = {}
        manual_source = next(
            (
                value.source.reference()
                if isinstance(value.source, ManualCSVSource)
                else {"path": value.source.source_file, "sha256": value.source.file_hash}
                for value in (supplied or {}).values()
                if value.source.source_file
            ),
            None,
        )
        record = GridRunRecord(
            request.grid, task.task_id, "failed", rerun_of=parent, manual_source=manual_source
        )

        def report(stage: Stage, count: int = 0) -> None:
            task.report(stage, offset + count, request.model, run_id)

        try:
            report("resolving_drivers")
            task.check_cancelled()
            # An unavailable backend may lack distribution metadata used by the cache key.
            self.models.check_availability(metadata)
            engine = _engine_metadata(metadata, revision)
            if metadata.model_id == "tmd_resnet":
                # Persist results, but do not reuse stochastic grids until the complete
                # device/batch replay contract is independently accepted.
                from thermodensity.models.tmd_resnet.runtime import WEIGHT_SHA256

                engine.update(
                    {
                        "stochastic_run_id": run_id,
                        "weights_sha256": WEIGHT_SHA256,
                        "chunk_size": request.chunk_size,
                        "cache_policy": "no_reuse_until_grid_replay_validation",
                    }
                )
            if point.driver_mode == DriverMode.DATABASE:
                report("synchronizing" if point.synchronize else "checking_database")
            drivers = self.models.resolve_drivers(point, metadata, supplied)
            warnings = self.models.validate_resolved(adapter, point, drivers).warnings
            task.check_cancelled()
            key = cache_key(request, drivers, engine)
            report("checking_cache")
            entry = self.cache.load(key, request, metadata.model_version, drivers, run_id)
            if entry and self.history.cache_origin(entry.owner_id) != (
                key,
                entry.result_hash,
                entry.sha256,
            ):
                logger.warning(
                    "Ignoring grid cache without matching successful history",
                    extra={"task_id": run_id},
                )
                entry = None
            if entry is None:
                self.history.mark_missing_outputs(key)
            task.check_cancelled()
            hit = entry is not None
            field = (
                entry.field if entry else self._calculate(request, adapter, drivers, task, report)
            )
            if entry is None:
                report("publishing", request.grid.size)
                entry = self.cache.publish(key, run_id, field, task.check_cancelled)
            result = replace(
                field,
                run_id=run_id,
                calculation_metadata={
                    **field.calculation_metadata,
                    **engine,
                    "provider_id": drivers.provider_id,
                    "warnings": warnings,
                    "started_at_utc": started.isoformat(),
                    "runtime_seconds": perf_counter() - start,
                },
            )
            self._record_completed(
                point,
                metadata,
                result,
                drivers,
                entry,
                hit,
                replace(record, cache_key=key),
                started,
            )
            if hit:
                report("cache_hit", request.grid.size)
        except (Exception, KeyboardInterrupt) as error:
            cancelled = isinstance(error, (SimulationCancelled, KeyboardInterrupt))
            status = "cancelled" if cancelled else "failed"
            self.history.record(
                run_id,
                point,
                metadata,
                drivers=drivers,
                result=None,
                git_commit=revision,
                started=started,
                runtime_seconds=perf_counter() - start,
                error=str(error) or status,
                grid_run=replace(record, status=status, cache_key=key),
                calculation_metadata={
                    **engine,
                    "software_version": __version__,
                    "warnings": warnings,
                },
            )
            logger.log(
                logging.INFO if cancelled else logging.ERROR,
                "Global %s %s: %s",
                request.model,
                status,
                error,
                extra={"task_id": run_id},
                exc_info=not cancelled,
            )
            error.run_id = run_id  # type: ignore[union-attr]
            raise

        logger.info(
            "Global %s %s",
            request.model,
            "cache hit" if hit else "completed",
            extra={"task_id": run_id},
        )
        return result

    def _record_completed(
        self,
        point: SimulationRequest,
        metadata: ModelMetadata,
        result: DensityField,
        drivers: ResolvedDrivers,
        entry: CacheEntry,
        hit: bool,
        record: GridRunRecord,
        started: datetime,
    ) -> None:
        assert result.run_id is not None
        try:
            self.history.record(
                result.run_id,
                point,
                metadata,
                drivers=drivers,
                result=result,
                git_commit=result.calculation_metadata["git_commit"],
                started=started,
                runtime_seconds=result.calculation_metadata["runtime_seconds"],
                grid_run=replace(
                    record,
                    status="cache_hit" if hit else "success",
                    cache_key=record.cache_key,
                    cached_from_run_id=entry.owner_id if hit else None,
                    output_path=entry.path,
                    output_sha256=entry.sha256,
                ),
            )
        except BaseException:
            if not hit:
                entry.path.unlink(missing_ok=True)
            raise

    @staticmethod
    def _calculate(
        request: GridRequest,
        adapter: DensityModel,
        drivers: ResolvedDrivers,
        task: SimulationTask,
        report: Callable[[Stage, int], None],
    ) -> DensityField:
        report("computing", 0)
        return run_grid(
            request,
            adapter,
            drivers,
            before_block=task.check_cancelled,
            after_block=lambda count: report("computing", count),
        )
