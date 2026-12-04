from datetime import timedelta

import numpy as np

from thermodensity.core.schemas import DensityField, DriverMode
from thermodensity.core.section import SectionTimeSeriesRequest
from thermodensity.data.database.schema import initialize_database
from thermodensity.data.repositories.model_runs import ModelRunRepository
from thermodensity.models.base import DriverRequirement, ModelMetadata, ValidationReport
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.registry import ModelRegistry
from thermodensity.services.model_service import ModelService
from thermodensity.services.section_service import SectionService


class SectionAdapter:
    def __init__(self):
        self.shapes = []
        self.metadata = ModelMetadata(
            "section",
            "Synthetic section fixture",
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
        return DensityField(request, "1", 1e-12 + drivers.values["flux"] * 1e-16)


def test_section_task_calculates_time_by_latitude_and_records_full_request(tmp_path):
    database = tmp_path / "db" / "thermodensity.duckdb"
    initialize_database(database)
    adapter = SectionAdapter()
    models = ModelService(
        ModelRegistry([adapter]), DriverResolver({}), ModelRunRepository(database)
    )
    service = SectionService(models)
    request = SectionTimeSeriesRequest(
        "section",
        "2025-01-01T00:00:00Z",
        "2025-01-01T03:00:00Z",
        timedelta(hours=1),
        400,
        "latitude",
        121.4737,
        5,
        driver_mode="manual",
    )
    tags = np.asarray(request.times_utc, dtype=object)[:, None]
    manual = {"section": {"flux": ManualValue(10, "sfu", tags)}}

    task = service.create_task([request], manual)
    (field,) = task.run()

    assert adapter.shapes == [(4, 37)]
    assert task.snapshot.completed == task.snapshot.total == 4 * 37
    np.testing.assert_array_equal(field.density_kg_m3, np.full((4, 37), 1.001e-12))
    row = models.history.get(field.run_id)
    assert len(row["request"]["time_utc"]) == 4
    assert row["request"]["latitude_deg"][0][:3] == [-90.0, -85.0, -80.0]
    assert row["request"]["longitude_deg"][0][:3] == [121.4737, 121.4737, 121.4737]
    assert row["inputs"][0]["actual_driver_values"][0] == [10.0] * 37
