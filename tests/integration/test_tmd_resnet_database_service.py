"""Actual isolated DuckDB + synthetic observations/backend; never fetch upstream."""

from datetime import UTC, datetime, timedelta
from threading import Event

import numpy as np
import pytest

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import DriverError, SimulationCancelled
from thermodensity.core.operation import operation_context
from thermodensity.data.ingestion.archive import store_raw
from thermodensity.data.providers.omni import OmniProvider
from thermodensity.data.providers.omni_daily import DAILY_PRODUCT
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.types import Observation, ProcessingLevel, Quality, TimeWindow
from thermodensity.models.drivers.tmd_resnet import PARAMETERS
from thermodensity.services.model_service import ModelService

STAMP = datetime(2025, 1, 1, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
DAY = timedelta(days=1)
VALUES = {
    "SYM-H": -6,
    "AE": 75,
    "bx_gsm": 0.46,
    "by_gsm": -0.06,
    "bz_gsm": 0.14,
    "proton_density": 7.24,
    "sw_speed": 327.75,
    "proton_temperature": 28752,
}


class SyntheticRuntime:
    version = "synthetic-no-backend"

    def availability(self):
        return None

    def native_samples(self, features, members, seed, *, batch_rows):
        return np.broadcast_to(
            np.linspace(1e-12, 3e-12, members)[:, None], (members, len(features))
        )


def seed(root, *, missing=None, missing_parameter=None):
    repo = ObservationRepository(root / "db/thermodensity.duckdb")
    minute = next(p for p in OmniProvider().products if p.product_id == "OMNI_HRO_1MIN")
    for product, start, count, step, parameters in (
        (minute, STAMP - timedelta(hours=57, minutes=8), 3429, MINUTE, VALUES),
        (DAILY_PRODUCT, STAMP - 40 * DAY, 81, DAY, {"F10.7": 120}),
    ):
        window = TimeWindow(start, start + count * step)
        rows = []
        for i in range(count):
            tag = start + i * step
            for name, value in parameters.items():
                if name == missing_parameter or (name, tag) == missing:
                    continue
                rows.append(
                    Observation(
                        tag,
                        name,
                        value,
                        str(value),
                        "sfu" if step == DAY else "synthetic raw unit",
                        "synthetic test data",
                        Quality.VALID,
                        ProcessingLevel.DEFINITIVE,
                    )
                )
        artifact = store_raw(
            root,
            product,
            "data",
            "https://example.invalid/synthetic",
            b"synthetic offline fixture",
            {},
            STAMP,
        )
        job = repo.start_job(product, window, STAMP)
        repo.complete_job(job, product, window, rows, (artifact,), STAMP, 1)
    return repo


def service(root):
    result = ModelService.from_settings(AppSettings(data_root=root))
    result.registry.get("tmd_resnet").runtime = SyntheticRuntime()
    return result


def point(**kwargs):
    return dict(
        model="tmd_resnet",
        time=STAMP,
        altitude_km=400,
        latitude=0,
        longitude=0,
        synchronize=False,
        **kwargs,
    )


def test_default_service_builds_database_inputs_and_persists_provenance(tmp_path, monkeypatch):
    seed(tmp_path)

    def no_sync(*args, **kwargs):
        pytest.fail("local-only run attempted synchronization")

    monkeypatch.setattr("thermodensity.models.drivers.tmd_resnet.httpx.Client", no_sync)
    models = service(tmp_path)
    try:
        field = models.calculate(**point())
        assert field.driver_mode.value == "database"
        assert field.density_std_kg_m3 > 0
        row = models.history.get(field.run_id)
        assert row["provider_id"] == "duckdb-omni-tmd-resnet"
        inputs = {v["parameter"]: v for v in row["inputs"]}
        assert inputs["f107"]["actual_driver_values"] == 120
        assert inputs["f107a"]["actual_driver_values"] == 120
        for name, parameter in PARAMETERS.items():
            np.testing.assert_allclose(
                inputs[name]["actual_driver_values"],
                [VALUES[parameter]] * 7,
                rtol=1e-12,
                atol=1e-12,
            )
            assert inputs[name]["source_records"][0]["observation_revision_ids"]
            if name in {"bx", "by", "bz", "sw_n", "sw_v", "sw_t"}:
                import json

                stats = json.loads(inputs[name]["method"])
                assert stats["valid_counts"] == [[1, 180, 180, 180, 180, 1260, 1440]]
            else:
                assert "sample_counts=[1,180,180,180,180,1260,1440]" in inputs[name]["method"]
        assert inputs["symh"]["driver_time_tags"][0].startswith("2025-01-01T00:00:00")
        assert inputs["bx"]["driver_time_tags"][0].startswith("2024-12-31T23:52:00")
    finally:
        models.close()


@pytest.mark.parametrize(
    "parameter,tag",
    [
        ("AE", STAMP - 21 * MINUTE),
        ("F10.7", STAMP + 40 * DAY),
        ("bx_gsm", STAMP - timedelta(hours=57, minutes=8)),
    ],
)
def test_missing_minute_or_solar_day_reports_exact_gap(tmp_path, parameter, tag):
    seed(tmp_path, missing=(parameter, tag))
    models = service(tmp_path)
    try:
        with pytest.raises(DriverError) as error:
            models.calculate(**point(model_options={"current_gap": "error"}))
        assert parameter in str(error.value) and tag.isoformat() in str(error.value)
        assert models.history.list_runs()[0]["status"] == "failed"
    finally:
        models.close()


def test_cancel_before_database_query(tmp_path, monkeypatch):
    models = service(tmp_path)

    def no_read(*args, **kwargs):
        pytest.fail("cancelled operation accessed observations")

    monkeypatch.setattr("thermodensity.services.data_service.DataService.query_dataframe", no_read)
    event = Event()
    event.set()
    try:
        with operation_context(None, event), pytest.raises(SimulationCancelled):
            models.calculate(**point())
    finally:
        models.close()


def test_cli_omitted_mode_uses_database(tmp_path, monkeypatch, capsys):
    import json

    from thermodensity.app import simulation_cli
    from thermodensity.services.simulation_service import SimulationService

    seed(tmp_path)
    models = service(tmp_path)
    simulation = SimulationService(models, tmp_path)
    monkeypatch.setattr(
        simulation_cli.SimulationService, "from_config", lambda **kwargs: simulation
    )

    class Export:
        def __init__(self, history):
            self.history = history

        def export(self, fields, path, **kwargs):
            assert fields[0].driver_mode.value == "database"
            path.mkdir(parents=True, exist_ok=True)
            (path / "summary.json").write_text(json.dumps({"map_warnings": []}))
            return path

    monkeypatch.setattr(simulation_cli, "GridExportService", Export)
    monkeypatch.setattr(
        "sys.argv",
        [
            "thermodensity-grid",
            "--model",
            "tmd_resnet",
            "--time",
            STAMP.isoformat(),
            "--altitude",
            "400",
            "--local-only",
            "--data-root",
            str(tmp_path),
            "--resolution",
            "5",
        ],
    )
    try:
        assert simulation_cli.main() == 0
        assert "task_id" in json.loads(capsys.readouterr().out)
    finally:
        models.close()
