from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from uuid import UUID

import numpy as np
import pytest

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.schemas import DensityField, DriverMode, SourceRecord
from thermodensity.data.database.migrations import MIGRATIONS
from thermodensity.data.database.schema import connect, initialize_database
from thermodensity.data.repositories.model_runs import ModelRunRepository
from thermodensity.models.base import DriverRequirement, ModelMetadata, ValidationReport
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.registry import ModelRegistry
from thermodensity.services.model_service import ModelService
from thermodensity.services.simulation_service import SimulationService

TIME = "2025-01-01T12:00:00Z"


class SampleAdapter:
    def __init__(self):
        self.calls = []
        self.fail_on_call = None
        self.metadata = ModelMetadata(
            "sample",
            "Sample",
            "1",
            None,
            "local",
            "local",
            (90, 1000),
            (DriverRequirement("flux", "sfu", "test", lambda stamp: (stamp,), 1, 100),),
            frozenset({DriverMode.MANUAL}),
            model_options={"variant": ("sample",)},
        )

    def get_metadata(self):
        return self.metadata

    def validate_inputs(self, request, drivers):
        return ValidationReport()

    def calculate(self, request, drivers):
        self.calls.append(request.shape)
        if len(self.calls) == self.fail_on_call:
            raise RuntimeError("test kernel fault")
        density = (
            1e-12
            + 1e-15 * request.latitude_deg
            + 1e-16 * request.longitude_deg
            + 1e-16 * drivers.values["flux"]
        )
        return DensityField(request, "1", density)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    adapter = SampleAdapter()
    path = tmp_path / "db" / "thermodensity.duckdb"
    initialize_database(path)
    resolver = DriverResolver({})
    resolve = resolver.resolve
    resolutions = []

    def capture(metadata, request, manual):
        resolutions.append(request.shape)
        return resolve(metadata, request, manual)

    monkeypatch.setattr(resolver, "resolve", capture)
    service = SimulationService(
        ModelService(ModelRegistry([adapter]), resolver, ModelRunRepository(path)), tmp_path
    )
    request = GridRequest("sample", TIME, 400, GlobalGrid(5), driver_mode="manual", chunk_size=1000)
    manual = {"sample": {"flux": ManualValue(10, "sfu", TIME)}}
    return service, adapter, request, manual, resolutions


def test_cache_keys_and_compact_history(setup):
    service, adapter, request, manual, resolutions = setup
    (first,) = service.run([request], manual)
    (second,) = service.run([replace(request, chunk_size=501)], manual)
    assert resolutions == [(), ()]
    assert adapter.calls == [(1000,), (1000,), (664,)]
    np.testing.assert_array_equal(first.density_kg_m3, second.density_kg_m3)
    source = service.history.get(first.run_id)
    hit = service.history.get(second.run_id)
    assert source["status"] == "success"
    assert hit["status"] == "cache_hit"
    assert hit["cached_from_run_id"] == UUID(first.run_id)
    assert source["input_hash"] != hit["input_hash"]
    assert source["cache_key"] == hit["cache_key"]
    assert source["result_hash"] == hit["result_hash"]
    assert source["result_hash"] != source["output_sha256"]
    assert source["output_sha256"] == hit["output_sha256"]
    assert len(source["request"]["grid"]["latitude"]) == 37
    assert len(source["request"]["grid"]["longitude"]) == 72
    assert source["inputs"][0]["actual_driver_values"] == 10
    assert source["inputs"][0]["driver_time_tags"] == "2025-01-01T12:00:00+00:00"

    for changed_request, value in [
        (request, replace(manual["sample"]["flux"], values=20)),
        (
            request,
            replace(
                manual["sample"]["flux"],
                source=SourceRecord(
                    "user", "manual", source_version="v2", quality_flags=("provisional",)
                ),
            ),
        ),
        (replace(request, model_options={"variant": "sample"}), manual["sample"]["flux"]),
    ]:
        (field,) = service.run([changed_request], {"sample": {"flux": value}})
        row = service.history.get(field.run_id)
        assert row["status"] == "success"
        assert row["cache_key"] != source["cache_key"]


@pytest.mark.parametrize("mutation", ["checking_cache", "between_blocks"])
def test_manual_array_snapshot_keeps_cache_and_cold_calculation_equal(setup, tmp_path, mutation):
    service, _, request, _, _ = setup
    owner = np.array(10.0)
    supplied = {"sample": {"flux": ManualValue(owner, "sfu", TIME)}}

    def mutate(update):
        if update.stage == "checking_cache" and mutation == "checking_cache":
            owner[...] = 99
        if (
            update.stage == "computing"
            and update.completed == 1000
            and mutation == "between_blocks"
        ):
            owner[...] = 99

    (first,) = service.run([request], supplied, progress=mutate)
    owner[...] = 10
    (hit,) = service.run([request], supplied)

    control_root = tmp_path / f"control-{mutation}"
    control_db = control_root / "db" / "thermodensity.duckdb"
    initialize_database(control_db)
    control = SimulationService(
        ModelService(
            ModelRegistry([SampleAdapter()]), DriverResolver({}), ModelRunRepository(control_db)
        ),
        control_root,
    )
    (cold,) = control.run([request], supplied)

    np.testing.assert_array_equal(first.density_kg_m3, cold.density_kg_m3)
    np.testing.assert_array_equal(hit.density_kg_m3, cold.density_kg_m3)
    first_row = service.history.get(first.run_id)
    hit_row = service.history.get(hit.run_id)
    assert first_row["inputs"][0]["actual_driver_values"] == 10
    assert hit_row["inputs"][0]["actual_driver_values"] == 10
    assert hit_row["status"] == "cache_hit"
    assert first_row["cache_key"] == hit_row["cache_key"]
    assert first_row["result_hash"] == hit_row["result_hash"]


@pytest.mark.parametrize("when", [0, 1000])
def test_worker_cancels_before_or_between_kernel_blocks(setup, when):
    service, adapter, request, manual, _ = setup
    progress = []

    def changed(update):
        progress.append(update)
        if update.stage == "computing" and update.completed == when:
            task.cancel()

    task = service.create_task([request], manual, progress=changed)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(task.run)
        with pytest.raises(SimulationCancelled):
            future.result()
    assert isinstance(task.exception(), SimulationCancelled)
    assert task.snapshot.stage == "cancelled"
    assert task.snapshot.total == request.grid.size
    assert len(adapter.calls) == when // 1000
    row = service.history.get(task.snapshot.run_id)
    assert row["status"] == "cancelled"
    assert row["task_id"] == UUID(task.task_id)
    assert row["output_path"] is None
    assert service.run([request], manual)[0].run_id


def test_cancel_requested_before_task_starts(setup):
    service, adapter, request, manual, resolutions = setup
    task = service.create_task([request], manual)
    task.cancel()
    with pytest.raises(SimulationCancelled) as error:
        task.run()
    assert service.history.get(error.value.run_id)["status"] == "cancelled"
    assert not adapter.calls and not resolutions


def test_kernel_error_and_corrupt_cache_can_be_retried(setup):
    service, adapter, request, manual, _ = setup
    adapter.fail_on_call = 2
    with pytest.raises(RuntimeError, match="kernel fault") as error:
        service.run([request], manual)
    row = service.history.get(error.value.run_id)
    assert row["status"] == "failed"
    assert row["result_hash"] is None
    assert not list(service.cache.directory.glob("*"))
    (first,) = service.run([request], manual)
    record = service.history.get(first.run_id)
    Path(record["output_path"]).write_bytes(b"broken zip")
    (second,) = service.run([request], manual)
    assert service.history.get(second.run_id)["status"] == "success"
    assert service.history.get(service.run([request], manual)[0].run_id)["status"] == "cache_hit"
    assert not list(service.cache.directory.glob("*.tmp"))


def test_concurrent_same_key_only_runs_one_kernel(setup):
    service, adapter, request, manual, _ = setup
    rendezvous = Barrier(2)

    def run():
        rendezvous.wait(timeout=5)
        return service.run([request], manual)[0]

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(run) for _ in range(2)]
        fields = [future.result(timeout=10) for future in futures]
    records = [service.history.get(field.run_id) for field in fields]
    assert sorted(record["status"] for record in records) == ["cache_hit", "success"]
    assert len(adapter.calls) == 3


def test_phase2_history_survives_phase3_migration(tmp_path):
    path = tmp_path / "phase2.duckdb"
    run_id = "21b569d2-7f76-4ea6-8b4b-ad8182ce0236"
    with connect(path, select_schema=False) as connection:
        connection.execute("CREATE SCHEMA thermodensity; SET schema = 'thermodensity'")
        connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER, applied_at_utc TIMESTAMPTZ)"
        )
        for version, migration in enumerate(MIGRATIONS[:2], start=1):
            connection.execute(migration)
            connection.execute(
                "INSERT INTO schema_migrations VALUES (?, current_timestamp)", [version]
            )
        connection.execute(
            """
            INSERT INTO model_runs (run_id, model_id, model_version, time_utc, altitude_km,
                                    status, request, result_hash)
            VALUES (?, 'nr', '2.1', current_timestamp, 400, 'success',
                    '{"latitude_deg": 42}', 'hash')
            """,
            [run_id],
        )
        connection.execute(
            """
            INSERT INTO model_run_inputs (run_id, parameter, time_utc, unit, source, product_id,
                                          quality_flag, processing_level, actual_driver_values)
            VALUES (?, 'flux', current_timestamp, 'sfu', 'test', 'manual',
                    'valid', 'unknown', '123')
            """,
            [run_id],
        )
    initialize_database(path)
    row = ModelRunRepository(path).get(run_id)
    assert row["request"] == {"latitude_deg": 42}
    assert row["inputs"][0]["actual_driver_values"] == 123
    assert row["result_hash"] == "hash"
    assert row["cached_from_run_id"] is None
    assert row["artifacts"] == []


def test_cache_is_invalidated_by_model_package_version(setup):
    service, adapter, request, manual, _ = setup
    (first,) = service.run([request], manual)
    adapter.metadata = replace(adapter.metadata, package_version="2")
    (second,) = service.run([request], manual)
    before = service.history.get(first.run_id)
    after = service.history.get(second.run_id)
    assert after["status"] == "success"
    assert before["cache_key"] != after["cache_key"]


def test_valid_cache_without_committed_origin_is_recomputed(setup):
    service, adapter, request, manual, _ = setup
    (first,) = service.run([request], manual)
    db = service.history.database_path
    with connect(db) as connection:
        connection.execute(
            "UPDATE model_runs SET output_sha256 = 'invalid' WHERE run_id = ?", [first.run_id]
        )
    (second,) = service.run([request], manual)
    assert service.history.get(second.run_id)["status"] == "success"
    assert len(adapter.calls) == 6


def test_publishing_cancellation_leaves_no_temp_file(setup):
    service, _, request, manual, _ = setup

    def changed(update):
        if update.stage == "publishing":
            task.cancel()

    task = service.create_task([request], manual, progress=changed)
    with pytest.raises(SimulationCancelled):
        task.run()
    assert not list(service.cache.directory.glob("*"))
    assert service.history.get(task.snapshot.run_id)["status"] == "cancelled"


def test_history_reopens_offline_and_links_rerun(setup, tmp_path, monkeypatch):
    from thermodensity.services.history_service import HistoryService
    from thermodensity.services.manual_drivers import load_manual_drivers

    service, adapter, request, _, _ = setup
    path = tmp_path / "manual.json"
    path.write_text(
        '{"sample":{"flux":{"values":10,"unit":"sfu","time_tags":"2025-01-01T12:00:00Z"}}}'
    )
    (first,) = service.run([request], load_manual_drivers(path))
    history = HistoryService(service.history, service.cache)
    record = history.details(first.run_id)
    assert history.list_runs(model="sample")[0]["run_id"] == UUID(first.run_id)
    reruns, manual, parents = history.prepare_rerun([first.run_id])
    (second,) = service.create_task(reruns, manual, parents=parents).run()
    rerun = history.details(second.run_id)
    assert rerun["request"]["rerun_of"] == first.run_id
    assert rerun["request"]["driver_revision_changed"] is False
    assert rerun["status"] == "cache_hit"
    path.unlink()
    with pytest.raises(ValueError, match="Manual"):
        history.prepare_rerun([first.run_id])
    monkeypatch.setattr(adapter, "calculate", lambda *args: pytest.fail("history used kernel"))
    reopened = history.open_result(first.run_id)
    assert reopened.run_id == first.run_id
    np.testing.assert_array_equal(reopened.density_kg_m3, first.density_kg_m3)
    Path(record["output_path"]).write_bytes(b"broken")
    with pytest.raises(ValueError, match="校验"):
        history.open_result(first.run_id)


@pytest.mark.parametrize("cached", [False, True])
def test_failed_history_record_only_removes_new_cache(setup, tmp_path, monkeypatch, cached):
    service, _, request, manual, _ = setup
    if cached:
        service.run([request], manual)
    cache = tmp_path / "cache"

    def files():
        return {path: path.read_bytes() for path in cache.rglob("*.npz")}

    before = files()
    assert bool(before) is cached
    original = service.history.record

    def fail(*args, **kwargs):
        if kwargs.get("result") is not None:
            raise OSError("synthetic history failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(service.history, "record", fail)
    with pytest.raises(OSError, match="history failure"):
        service.run([request], manual)
    assert files() == before


def test_inconsistent_history_cannot_be_displayed_or_exported(setup, tmp_path, monkeypatch):
    from thermodensity.services.export_service import GridExportService
    from thermodensity.services.history_service import HistoryService, request_from_run

    service, _, request, manual, _ = setup
    history = HistoryService(service.history, service.cache)
    exports = GridExportService(service.history)
    (field,) = service.run([request], manual)
    run = history.details(field.run_id)
    with pytest.raises(ValueError, match="网格文件"):
        request_from_run({"request": {}})
    with pytest.raises(ValueError, match="网格定义"):
        request_from_run({"request": {"grid": {"resolution_deg": 5}}})
    with pytest.raises(ValueError, match="找不到"):
        history.details(str(UUID(int=0)))
    with pytest.raises(ValueError, match="记录可校验"):
        history._reload_manual({"request": {}, "inputs": []}, "sample")
    path = tmp_path / "changed.json"
    path.write_text("{}")
    source = {"source_file": str(path), "file_hash": "a" * 64, "product_id": "manual-json"}
    with pytest.raises(ValueError, match="校验失败"):
        history._reload_manual({"request": {}, "inputs": [{"source_records": [source]}]}, "sample")
    with pytest.raises(ValueError, match="distinct"):
        exports.export([field, field], tmp_path / "export")
    with pytest.raises(ValueError, match="recorded"):
        exports.export([replace(field, run_id=None)], tmp_path / "export")
    with pytest.raises(ValueError, match="completed"):
        exports.export([replace(field, model_version="bad")], tmp_path / "export")

    for change, message in (
        (dict(status="failed"), "没有完整"),
        (dict(cache_key="bad"), "缓存键"),
        (dict(output_path=str(tmp_path / "missing")), "结果缓存缺失"),
    ):
        monkeypatch.setattr(service.history, "get", lambda _, change=change: run | change)
        with pytest.raises(ValueError, match=message):
            history.open_grid(field.run_id)
    monkeypatch.setattr(service.history, "get", lambda _: run | {"altitude_km": 500})
    with pytest.raises(ValueError, match="coordinates"):
        exports.export([field], tmp_path / "export")
    assert not (tmp_path / "export").exists()


def test_export_record_failure_removes_unregistered_bundle(setup, tmp_path, monkeypatch):
    from thermodensity.services.export_service import GridExportService

    service, _, request, manual, _ = setup
    fields = service.run([request], manual)
    output = tmp_path / "exports"

    def fail(artifacts):
        raise OSError("synthetic registry failure")

    monkeypatch.setattr(service.history, "add_artifacts", fail)
    with pytest.raises(OSError, match="registry failure"):
        GridExportService(service.history).export(fields, output)
    assert not list(output.iterdir())


def test_tasks_do_not_accept_unrelated_drivers(setup):
    from functools import partial

    from thermodensity.core.exceptions import ModelError
    from thermodensity.services.time_series_service import create_series_task

    service, adapter, request, _, _ = setup
    for create in (service.create_task, partial(create_series_task, service.models)):
        with pytest.raises(ValueError, match="unique"):
            create([request, request])
        with pytest.raises(ValueError, match="outside"):
            create([request], {"missing": {}})
    altered = replace(request, model_options={"unknown": "bad"})
    with pytest.raises(ModelError, match="Invalid model option"):
        service.models.resolve_drivers(altered.field_request(), adapter.get_metadata(), None)
    assert not adapter.calls
