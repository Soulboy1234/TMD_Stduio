from datetime import timedelta

import numpy as np
import pytest

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.core.schemas import DensityField, DriverMode
from thermodensity.core.time_series import PointTimeSeriesRequest
from thermodensity.data.database.schema import initialize_database
from thermodensity.data.repositories.model_runs import ModelRunRepository
from thermodensity.models.base import DriverRequirement, ModelMetadata, ValidationReport
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.registry import ModelRegistry
from thermodensity.services.model_service import ModelService
from thermodensity.services.time_series_service import TimeSeriesService


class SeriesAdapter:
    def __init__(self):
        self.shapes = []
        self.on_calculate = None
        self.metadata = ModelMetadata(
            "series",
            "Synthetic series fixture",
            "1",
            None,
            "synthetic fixture",
            "synthetic fixture",
            (90, 1000),
            (DriverRequirement("flux", "sfu", "fixture", lambda stamp: (stamp,), 1, 500),),
            frozenset({DriverMode.MANUAL}),
        )

    def get_metadata(self):
        return self.metadata

    def validate_inputs(self, request, drivers):
        return ValidationReport()

    def calculate(self, request, drivers):
        self.shapes.append(request.shape)
        if self.on_calculate is not None:
            self.on_calculate()
        return DensityField(request, "1", 1e-12 + drivers.values["flux"] * 1e-16)


def test_time_series_task_calculates_vector_and_records_full_request(tmp_path):
    database = tmp_path / "db" / "thermodensity.duckdb"
    initialize_database(database)
    adapter = SeriesAdapter()
    models = ModelService(
        ModelRegistry([adapter]), DriverResolver({}), ModelRunRepository(database)
    )
    service = TimeSeriesService(models)
    request = PointTimeSeriesRequest(
        "series",
        "2025-01-01T00:00:00Z",
        "2025-01-01T03:00:00Z",
        timedelta(hours=1),
        400,
        31.2304,
        121.4737,
        driver_mode="manual",
    )
    manual = {
        "series": {
            "flux": ManualValue(10, "sfu", request.times_utc),
        }
    }

    task = service.create_task([request], manual)
    (field,) = task.run()

    assert adapter.shapes == [(4,)]
    assert task.snapshot.completed == task.snapshot.total == 4
    np.testing.assert_array_equal(field.density_kg_m3, np.full(4, 1.001e-12))
    row = models.history.get(field.run_id)
    assert len(row["request"]["time_utc"]) == 4
    assert row["request"]["latitude_deg"] == [31.2304] * 4
    assert row["inputs"][0]["actual_driver_values"] == [10.0] * 4


def test_time_series_cancel_requested_during_model_keeps_completed_field(tmp_path):
    database = tmp_path / "db" / "thermodensity.duckdb"
    initialize_database(database)
    adapter = SeriesAdapter()
    models = ModelService(
        ModelRegistry([adapter]), DriverResolver({}), ModelRunRepository(database)
    )
    service = TimeSeriesService(models)
    request = PointTimeSeriesRequest(
        "series",
        "2025-01-01T00:00:00Z",
        "2025-01-01T01:00:00Z",
        timedelta(hours=1),
        400,
        0,
        0,
        driver_mode="manual",
    )
    manual = {"series": {"flux": ManualValue(10, "sfu", request.times_utc)}}
    task = service.create_task([request], manual)
    adapter.on_calculate = task.cancel

    with pytest.raises(SimulationCancelled):
        task.run()

    assert task.snapshot.stage == "cancelled"
    assert len(task.completed_fields) == 1
    assert models.history.get(task.completed_fields[0].run_id)["status"] == "success"
