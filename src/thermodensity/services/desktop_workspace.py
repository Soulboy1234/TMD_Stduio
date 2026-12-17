"""Open the selected data workspace and share the same services as the CLI."""

from dataclasses import dataclass

from thermodensity.app.bootstrap import prepare_directories
from thermodensity.core.config import AppSettings
from thermodensity.data.database.schema import initialize_database
from thermodensity.services.desktop_data import DesktopDataService
from thermodensity.services.export_service import GridExportService
from thermodensity.services.history_service import HistoryService
from thermodensity.services.model_service import ModelService
from thermodensity.services.orbit_service import OrbitService
from thermodensity.services.result_lifecycle import ResultLifecycleService
from thermodensity.services.section_service import SectionService
from thermodensity.services.simulation_service import SimulationService
from thermodensity.services.time_series_service import TimeSeriesService


@dataclass(frozen=True)
class DesktopWorkspace:
    settings: AppSettings
    simulation: SimulationService
    time_series: TimeSeriesService
    section: SectionService
    history: HistoryService
    export: GridExportService
    data: DesktopDataService
    orbit: OrbitService
    results: ResultLifecycleService

    @classmethod
    def open(cls, settings: AppSettings) -> "DesktopWorkspace":
        prepare_directories(settings)
        initialize_database(settings.database_path)
        results = ResultLifecycleService(settings.database_path)
        models = ModelService.from_settings(settings)
        try:
            simulation = SimulationService(models, settings.data_root)
            return cls(
                settings,
                simulation,
                TimeSeriesService(models),
                SectionService(models),
                HistoryService(simulation.history, simulation.cache, models),
                GridExportService(simulation.history),
                DesktopDataService(settings),
                OrbitService(models, settings.data_root),
                results,
            )
        except BaseException:
            models.close()
            raise

    def close(self) -> None:
        self.simulation.models.close()
