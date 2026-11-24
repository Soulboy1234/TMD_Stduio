from pathlib import Path

import pytest

from thermodensity.core.exceptions import DriverError
from thermodensity.core.schemas import DensityField, DriverMode
from thermodensity.data.database.migrations import MIGRATIONS
from thermodensity.data.database.schema import connect, initialize_database
from thermodensity.data.repositories.model_runs import ModelRunRepository
from thermodensity.models.base import ModelMetadata, ValidationReport
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.registry import ModelRegistry
from thermodensity.services.model_service import ModelService


class TestAdapter:
    __test__ = False

    def get_metadata(self):
        return ModelMetadata(
            "test",
            "Test",
            "1",
            None,
            "local",
            "local",
            (90, 1000),
            (),
            frozenset({DriverMode.MANUAL}),
        )

    def validate_inputs(self, request, drivers):
        return ValidationReport()

    def calculate(self, request, drivers):
        return DensityField(request, "1", 1e-12)


def test_history_is_queryable_across_connections(tmp_path: Path):
    db = tmp_path / "test.duckdb"
    initialize_database(db)
    service = ModelService(
        ModelRegistry([TestAdapter()]), DriverResolver({}), ModelRunRepository(db)
    )
    point = dict(
        model="test", time="2025-01-01T00:00:00Z", altitude_km=400, latitude=2, longitude=1
    )
    result = service.calculate(**point, driver_mode="manual")
    row = ModelRunRepository(db).get(result.run_id)
    assert row["request"]["latitude_deg"] == 2
    assert row["driver_mode"] == "manual"
    assert row["status"] == "success"
    assert row["calculation_metadata"]["model_status"] == "experimental"
    assert row["input_hash"] and row["result_hash"]
    with pytest.raises(DriverError) as error:
        service.calculate(**point)
    row = ModelRunRepository(db).get(error.value.run_id)
    assert row["status"] == "failed"
    assert row["inputs"] == []
    assert ModelRunRepository(db).get("00000000-0000-0000-0000-000000000000") is None


def test_phase1_model_rows_survive_migration(tmp_path):
    path = tmp_path / "legacy.duckdb"
    run_id = "21b569d2-7f76-4ea6-8b4b-ad8182ce0236"
    with connect(path, select_schema=False) as conn:
        conn.execute("CREATE SCHEMA thermodensity; SET schema = 'thermodensity'")
        conn.execute("CREATE TABLE schema_migrations(version INTEGER, applied_at_utc TIMESTAMPTZ)")
        conn.execute(MIGRATIONS[0])
        conn.execute("INSERT INTO schema_migrations VALUES (1, current_timestamp)")
        conn.execute(
            "INSERT INTO model_runs VALUES (?, 'test', '1', current_timestamp, 400, 2, "
            "NULL, NULL, 1, 'success')",
            [run_id],
        )
        conn.execute(
            "INSERT INTO model_run_inputs VALUES (?, 'ap', current_timestamp, 4, 'index', "
            "'gfz', 'ap', NULL, 'valid', 'definitive')",
            [run_id],
        )
    initialize_database(path)
    record = ModelRunRepository(path).get(run_id)
    assert record["altitude_km"] == 400
    assert record["inputs"][0]["value"] == 4
    assert ModelRunRepository(path).list_runs()[0]["warnings"] == []
