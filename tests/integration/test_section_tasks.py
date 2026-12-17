import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import numpy as np
import pytest

from thermodensity.compute.cache import GridCache
from thermodensity.core.result import encode_json
from thermodensity.core.schemas import DensityField, DriverMode
from thermodensity.core.section import SectionTimeSeriesRequest
from thermodensity.data.database.schema import connect, initialize_database, transaction
from thermodensity.data.repositories import model_runs
from thermodensity.data.repositories.model_runs import ModelRunRepository
from thermodensity.models.base import DriverRequirement, ModelMetadata, ValidationReport
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.registry import ModelRegistry
from thermodensity.services.history_service import HistoryService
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


@pytest.mark.parametrize("axis,vary", [("latitude", False), ("longitude", True)])
def test_long_section_round_trip_matches_full_history(tmp_path, monkeypatch, axis, vary):
    database = tmp_path / "db" / "thermodensity.duckdb"
    initialize_database(database)
    repository = ModelRunRepository(database)
    models = ModelService(ModelRegistry([SectionAdapter()]), DriverResolver({}), repository)
    request = SectionTimeSeriesRequest(
        "section",
        "2024-12-31T23:30:00Z",
        "2025-01-03T23:30:00Z",
        timedelta(hours=1),
        400,
        axis,
        -0.0,
        2,
        driver_mode="manual",
    )
    samples = request.sampling_request()
    flux = np.broadcast_to(np.arange(request.time_count)[:, None] + 12.0, samples.shape).copy()
    if vary:
        flux[-1, -1] += 0.25
    manual = {"section": {"flux": ManualValue(flux, "sfu", samples.time_utc)}}
    service = SectionService(models)
    (result,) = service.create_task([request], manual).run()
    with connect(database) as conn:
        packed, values, tags = conn.execute(
            "SELECT request, actual_driver_values, driver_time_tags "
            "FROM model_runs JOIN model_run_inputs USING(run_id)"
        ).fetchone()
    layout = json.loads(packed)["section_broadcast"]
    assert layout["shape"] == list(samples.shape)
    assert layout["driver_time_tags"] == ["flux"]
    assert layout["actual_driver_values"] == ([] if vary else ["flux"])
    assert len(json.loads(values)[0]) == (samples.shape[1] if vary else 1)
    assert len(json.loads(tags)[0]) == 1

    # Write the same request in the pre-optimization representation into the same database.
    monkeypatch.setattr(model_runs, "section_request", lambda _, data: data)
    (legacy,) = service.create_task([request], manual).run()
    new = repository.get(result.run_id)
    old = repository.get(legacy.run_id)
    assert new["input_hash"] == old["input_hash"]
    assert new["result_hash"] == old["result_hash"]
    assert encode_json(new["request"]) == encode_json(old["request"])
    assert len(packed) < len(encode_json(old["request"])) // 10
    for key in ("actual_driver_values", "driver_time_tags", "source_records"):
        assert new["inputs"][0][key] == old["inputs"][0][key]
    np.testing.assert_array_equal(new["inputs"][0]["actual_driver_values"], flux)
    history = HistoryService(repository, GridCache(tmp_path / "cache"))
    history.save_group("section", str(uuid4()), datetime.now(UTC), [result, legacy], None)
    loaded = history.stored_samples([result.run_id, legacy.run_id]).load()
    for field in loaded.fields:
        np.testing.assert_array_equal(field.request.time_utc, samples.time_utc)
        np.testing.assert_array_equal(field.density_kg_m3, result.density_kg_m3)

    damaged = json.loads(packed)
    damaged["altitude_km"][0][-1] += 1
    with transaction(database) as conn:
        conn.execute(
            "UPDATE model_runs SET request=? WHERE run_id=?", [encode_json(damaged), result.run_id]
        )
    with pytest.raises(ValueError, match="输入校验失败"):
        repository.get(result.run_id)
    assert repository.get(legacy.run_id) == old
