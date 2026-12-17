"""Application boundary for point and broadcast atmospheric model calculations."""

import logging
import subprocess
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from threading import Event
from time import perf_counter
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from numpy.typing import ArrayLike

from thermodensity import __version__
from thermodensity.core.config import AppSettings, load_settings
from thermodensity.core.exceptions import ModelError
from thermodensity.core.logging import WorkspaceLogging, configure_logging
from thermodensity.core.schemas import (
    DensityField,
    DriverInterpolation,
    DriverMode,
    QualityPolicy,
    SimulationRequest,
)
from thermodensity.core.workspace_lock import database_root, workspace_lock
from thermodensity.data.repositories.model_runs import ModelRunRepository
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.models.base import (
    DensityModel,
    ModelMetadata,
    ModelStatus,
    ResolvedDrivers,
    ValidationReport,
    validate_altitude,
)
from thermodensity.models.drivers.database import DatabaseDriverReader, gfz_sync
from thermodensity.models.drivers.jb2008 import Jb2008DatabaseProvider
from thermodensity.models.drivers.jb2008_automatic import Jb2008AutomaticProvider
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.drivers.nrlmsis_automatic import NrlmsisAutomaticProvider
from thermodensity.models.drivers.nrlmsis_database import NrlmsisDatabaseProvider
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.drivers.tmd_resnet import TmdResNetDatabaseProvider, omni_sync
from thermodensity.models.dtm2013 import DTM2013
from thermodensity.models.dtm2020 import DTM2020, DTM2020_RESEARCH
from thermodensity.models.jb2008 import Jb2008
from thermodensity.models.nrlmsis21 import Nrlmsis21
from thermodensity.models.registry import ModelRegistry
from thermodensity.models.tmd_resnet import TmdResNet
from thermodensity.services.data_service import DataService

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from thermodensity.orbit.atmosphere import PreparedEnvironment
    from thermodensity.orbit.schemas import EnvironmentConfig


def _git_commit() -> str | None:
    module = Path(__file__).resolve()
    root = module.parents[3]
    if not (root / ".git").exists():
        try:
            return (module.parents[1] / "_build_revision.txt").read_text("ascii").strip()
        except OSError:
            return None
    try:
        return subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            timeout=3,
            text=True,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return None


@dataclass(frozen=True)
class PreparedModel:
    adapter: DensityModel
    drivers: ResolvedDrivers
    report: ValidationReport


class ModelService:
    def __init__(
        self,
        registry: ModelRegistry,
        resolver: DriverResolver,
        history: ModelRunRepository,
        logging_scope: WorkspaceLogging | None = None,
    ) -> None:
        self.registry = registry
        self.orbit_model_enabled: Callable[[str], bool] = lambda model: True
        self.orbit_sync_allowed: Callable[[str], bool] = lambda model: False
        self.resolver = resolver
        self.history = history
        self._logging_scope = logging_scope

    @classmethod
    def from_config(cls, *, data_root: Path | None = None) -> "ModelService":
        settings = load_settings()
        if data_root is not None:
            settings = type(settings).model_validate(
                {**settings.model_dump(), "data_root": data_root}
            )
        return cls.from_settings(settings)

    @classmethod
    def from_settings(cls, settings: AppSettings) -> "ModelService":
        logging_scope = configure_logging(settings.log_dir, settings.log_level)
        try:
            observations = ObservationRepository(settings.database_path)
            reader = DatabaseDriverReader(
                DataService(observations), partial(gfz_sync, settings, observations)
            )
            history = ModelRunRepository(settings.database_path)
            history.recover_exports(settings.data_root / "exports")
            return cls(
                ModelRegistry(
                    [Nrlmsis21(), Jb2008(), DTM2013, DTM2020, DTM2020_RESEARCH, TmdResNet()]
                ),
                DriverResolver(
                    {
                        ("nrlmsis21", DriverMode.AUTOMATIC): NrlmsisAutomaticProvider(),
                        ("nrlmsis21", DriverMode.DATABASE): NrlmsisDatabaseProvider(reader),
                        ("jb2008", DriverMode.AUTOMATIC): Jb2008AutomaticProvider(settings),
                        ("jb2008", DriverMode.DATABASE): Jb2008DatabaseProvider(reader),
                        ("tmd_resnet", DriverMode.DATABASE): TmdResNetDatabaseProvider(
                            DatabaseDriverReader(
                                DataService(observations),
                                partial(omni_sync, settings, observations),
                            )
                        ),
                    }
                ),
                history,
                logging_scope,
            )
        except BaseException:
            logging_scope.close()
            raise

    def logging_context(self) -> AbstractContextManager[None]:
        return self._logging_scope.activate() if self._logging_scope else nullcontext()

    def close(self) -> None:
        if self._logging_scope is not None:
            self._logging_scope.close()
            self._logging_scope = None

    def prepare_orbit_evaluator(
        self,
        config: "EnvironmentConfig",
        window: tuple[datetime, datetime],
        cancelled: Event | None = None,
    ) -> "PreparedEnvironment":
        """Build a run-owned evaluator; stage calls do not query history or providers."""
        from thermodensity.services.orbit_environment_service import prepare_environment

        # Frozen reruns and same-trajectory comparisons also invoke the model.
        if config.model and not self.orbit_model_enabled(config.model):
            raise ModelError("请先在模型管理中启用所选模型")
        return prepare_environment(self, config, window, cancelled)

    def calculate(
        self,
        *,
        model: str,
        time: Any,
        altitude_km: ArrayLike,
        latitude: ArrayLike,
        longitude: ArrayLike,
        driver_mode: DriverMode | str | None = None,
        manual_drivers: Mapping[str, ManualValue] | None = None,
        quality_policy: QualityPolicy | None = None,
        driver_interpolation: DriverInterpolation | str | None = None,
        synchronize: bool = True,
        chunk_size: int = 16384,
        model_options: Mapping[str, str] | None = None,
    ) -> DensityField:
        if driver_mode is None:
            driver_mode = self.registry.get(model).get_metadata().default_driver_mode
        if driver_interpolation is None:
            driver_interpolation = (
                self.registry.get(model).get_metadata().default_database_interpolation
                if driver_mode == DriverMode.DATABASE
                else DriverInterpolation.STEP
            )
        request = SimulationRequest(
            model=model,
            time=time,
            altitude_km=altitude_km,
            latitude=latitude,
            longitude=longitude,
            driver_mode=driver_mode,
            quality_policy=quality_policy,
            driver_interpolation=driver_interpolation,
            synchronize=synchronize,
            chunk_size=chunk_size,
            model_options=model_options,
        )
        return self.run(request, manual_drivers)

    @staticmethod
    def check_availability(metadata: ModelMetadata) -> None:
        if metadata.status == ModelStatus.UNAVAILABLE:
            raise ModelError(
                f"{metadata.model_id} status is {metadata.status}. {metadata.validation_status}"
            )
        if metadata.status == ModelStatus.LICENSE_PENDING:
            raise ModelError(f"{metadata.model_id} status is {metadata.status}")

    def resolve_drivers(
        self,
        request: SimulationRequest,
        metadata: ModelMetadata,
        manual_drivers: Mapping[str, ManualValue] | None,
        *,
        resolver: DriverResolver | None = None,
    ) -> ResolvedDrivers:
        self.check_availability(metadata)
        for option, selected in request.model_options.items():
            choices = metadata.model_options.get(option, ())
            if selected not in choices:
                raise ModelError(f"Invalid model option {option}={selected!r} for {request.model}")
        geometry = validate_altitude(request, metadata)
        if not geometry.allowed:
            raise ModelError("; ".join(geometry.errors))
        return (resolver or self.resolver).resolve(metadata, request, manual_drivers)

    @staticmethod
    def validate_resolved(
        adapter: DensityModel, request: SimulationRequest, drivers: ResolvedDrivers
    ) -> ValidationReport:
        report = adapter.validate_inputs(request, drivers)
        if not report.allowed:
            raise ModelError("; ".join(report.errors))
        return replace(report, warnings=report.warnings + drivers.quality_warnings())

    def prepare(
        self,
        request: SimulationRequest,
        manual_drivers: Mapping[str, ManualValue] | None = None,
    ) -> PreparedModel:
        adapter = self.registry.get(request.model)
        drivers = self.resolve_drivers(request, adapter.get_metadata(), manual_drivers)
        return PreparedModel(adapter, drivers, self.validate_resolved(adapter, request, drivers))

    def run(
        self,
        request: SimulationRequest,
        manual_drivers: Mapping[str, ManualValue] | None = None,
    ) -> DensityField:
        with self.logging_context():
            return self._run(request, manual_drivers)[0]

    def run_with_drivers(
        self,
        request: SimulationRequest,
        manual_drivers: Mapping[str, ManualValue] | None = None,
    ) -> tuple[DensityField, ResolvedDrivers]:
        """Same run as :meth:`run`, also returning the drivers the kernel received."""
        with self.logging_context():
            return self._run(request, manual_drivers)

    def _run(
        self,
        request: SimulationRequest,
        manual_drivers: Mapping[str, ManualValue] | None = None,
    ) -> tuple[DensityField, ResolvedDrivers]:
        with workspace_lock(database_root(self.history.database_path)):
            adapter = self.registry.get(request.model)
            metadata = adapter.get_metadata()
            run_id = str(uuid4())
            revision = _git_commit()
            started = datetime.now(UTC)
            start = perf_counter()
            drivers: ResolvedDrivers | None = None
            warnings: tuple[str, ...] = ()
            try:
                drivers = self.resolve_drivers(request, metadata, manual_drivers)
                warnings = self.validate_resolved(adapter, request, drivers).warnings
                field = adapter.calculate(request, drivers)
                if field.request is not request or field.model_version != metadata.model_version:
                    raise ModelError("Adapter returned an inconsistent request or model version")
                result = replace(
                    field,
                    run_id=run_id,
                    driver_metadata=drivers.provenance,
                    provenance_status=drivers.provenance_status,
                    calculation_metadata={
                        **field.calculation_metadata,
                        "package_version": metadata.package_version,
                        "software_version": __version__,
                        "git_commit": revision,
                        "warnings": warnings,
                        "model_status": metadata.status,
                        "validation_status": metadata.validation_status,
                        "license_status": metadata.license_status,
                        "provider_id": drivers.provider_id,
                        "runtime_seconds": perf_counter() - start,
                    },
                )
            except (Exception, KeyboardInterrupt) as error:
                logger.warning(
                    "Model %s failed: %s", metadata.model_id, error, extra={"task_id": run_id}
                )
                self.history.record(
                    run_id,
                    request,
                    metadata,
                    drivers=drivers,
                    result=None,
                    git_commit=revision,
                    started=started,
                    runtime_seconds=perf_counter() - start,
                    error=str(error),
                    calculation_metadata={"warnings": warnings} if warnings else None,
                )
                if isinstance(error, Exception):
                    error.run_id = run_id  # type: ignore[attr-defined]
                raise
            self.history.record(
                run_id,
                request,
                metadata,
                drivers=drivers,
                result=result,
                git_commit=revision,
                started=started,
                runtime_seconds=perf_counter() - start,
            )
            logger.info("Model %s completed", metadata.model_id, extra={"task_id": run_id})
            assert drivers is not None
            return result, drivers
