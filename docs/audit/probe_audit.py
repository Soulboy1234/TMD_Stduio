"""Offline audit evidence for e3cd45e. All input data and kernel outputs are synthetic."""

import runpy
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import numpy as np
import pytest

from thermodensity.compute.comparison import compare_density
from thermodensity.core.exceptions import StorageError
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.schemas import DriverMode, QualityPolicy, SimulationRequest, SourceRecord
from thermodensity.data.coverage import CoverageState
from thermodensity.data.database.schema import initialize_database
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.data.repositories.model_runs import ModelRunRepository
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService, SyncPolicy
from thermodensity.data.types import TimeWindow, parse_utc
from thermodensity.models.drivers.database import DatabaseDriverReader
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.drivers.nrlmsis_database import NrlmsisDatabaseProvider
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.jb2008 import JB_REQUIREMENTS, Jb2008
from thermodensity.models.nrlmsis21 import MSIS_REQUIREMENTS, Nrlmsis21
from thermodensity.models.registry import ModelRegistry
from thermodensity.services.backup_service import create_backup
from thermodensity.services.data_service import DataService
from thermodensity.services.history_service import HistoryService
from thermodensity.services.model_service import ModelService
from thermodensity.services.simulation_service import SimulationService

ROOT = Path(__file__).resolve().parents[2]
STAMP = datetime(2025, 1, 1, 12, tzinfo=UTC)
DAY = timedelta(days=1)


def sampling(model="nrlmsis21", **changes):
    return SimulationRequest(
        **(
            dict(
                model=model,
                time=STAMP,
                altitude_km=400,
                latitude=0,
                longitude=0,
                driver_mode="manual",
            )
            | changes
        )
    )


def manual(requirements, stamp=STAMP):
    items = {}
    for rule in requirements:
        tags = rule.time_tags(stamp)
        items[rule.name] = ManualValue(
            110 if rule.unit == "sfu" else 8, rule.unit, tags if len(tags) > 1 else tags[0]
        )
    return items


def sample_grid(root):
    # This existing test adapter has a latitude/longitude gradient and a linear flux term.
    adapter = runpy.run_path(str(ROOT / "tests/integration/test_grid_tasks.py"))["SampleAdapter"]()
    db = root / "db" / "thermodensity.duckdb"
    initialize_database(db)
    service = SimulationService(
        ModelService(ModelRegistry([adapter]), DriverResolver({}), ModelRunRepository(db)), root
    )
    grid = GridRequest("sample", STAMP, 400, GlobalGrid(5), driver_mode="manual")
    value = np.array(10.0)
    return service, grid, value, {"sample": {"flux": ManualValue(value, "sfu", STAMP)}}


def test_001_mutable_driver(tmp_path):
    service, grid, owner, supplied = sample_grid(tmp_path / "root")

    def change(update):
        if update.stage == "checking_cache":
            owner[...] = 99

    (first,) = service.run([grid], supplied, progress=change)
    owner[...] = 10
    (second,) = service.run([grid], supplied)
    row = service.history.get(second.run_id)
    assert row["status"] == "cache_hit" and row["inputs"][0]["actual_driver_values"] == 10
    assert service.history.get(first.run_id)["inputs"][0]["actual_driver_values"] == 99
    np.testing.assert_array_equal(second.density_kg_m3, first.density_kg_m3)
    (fresh,) = sample_grid(tmp_path / "control")[0].run([grid], supplied)
    np.testing.assert_allclose(second.density_kg_m3 - fresh.density_kg_m3, 8.9e-15, atol=0)


def test_002_storm_width():
    req = sampling(model_options={"geomagnetic_activity": "storm"})
    inputs = manual(MSIS_REQUIREMENTS)
    adapter = Nrlmsis21()
    result = DriverResolver({}).resolve(adapter.get_metadata(), req, inputs)
    assert adapter.validate_inputs(req, result).allowed
    assert result.values["ap_history"].tolist() == [8] * 6


def gfz_fixture(root, *, fail_on_refresh=False):
    repo = ObservationRepository(root / "db" / "thermodensity.duckdb")
    product = GfzProvider()
    clock = STAMP
    failed = False
    errors = []

    def fetch(request):
        if failed:
            return httpx.Response(503)
        params = request.url.params
        key = params["index"]
        start, end = map(parse_utc, (params["start"], params["end"]))
        step = timedelta(hours=3) if key == "ap" else DAY
        times = [start + i * step for i in range((end - start) // step + 1)]
        # Deliberately no real data. One day is provisional for the provenance check.
        data = {
            "datetime": [t.isoformat() for t in times],
            key: [100 + (t - STAMP).days / 10 if key == "Fobs" else 8 for t in times],
            "status": [
                "pre" if fail_on_refresh or t.date() == STAMP.date() else "def" for t in times
            ],
        }
        return httpx.Response(200, json=data)

    @contextmanager
    def sync():
        with httpx.Client(transport=httpx.MockTransport(fetch)) as client:
            service = DataSynchronizationService(
                repo,
                root,
                client,
                (product,),
                now=lambda: clock,
                policy=SyncPolicy(max_attempts=1, min_request_interval=0),
            )
            yield service

    req = sampling(driver_mode="database", model_options={"geomagnetic_activity": "daily"})
    reader = DatabaseDriverReader(DataService(repo), sync)
    provider = NrlmsisDatabaseProvider(reader)
    resolver = DriverResolver({("nrlmsis21", DriverMode.DATABASE): provider})
    result = resolver.resolve(Nrlmsis21().get_metadata(), req)
    if fail_on_refresh:
        clock += 2 * DAY
        failed = True
        result = resolver.resolve(Nrlmsis21().get_metadata(), req)
        errors = repo.download_jobs(status="failed").error_message.tolist()
        with sync() as service:
            p = service.product("gfz", "Ap")
            day = STAMP.replace(hour=0)
            state = service.check_coverage(p, TimeWindow(day, day + DAY)).spans[0].state
            assert state == CoverageState.STALE
    return result, errors


def test_003_stale_refresh(tmp_path):
    result, errors = gfz_fixture(tmp_path, fail_on_refresh=True)
    assert errors and all("503" in error for error in errors)
    assert result.values["Ap"] == 8
    assert result.provenance_status == "complete"
    assert all("stale" not in s.quality_flags for t in result.provenance for s in t.sources)
    assert all("503" not in w and "刷新" not in w for w in result.quality_warnings())


def test_004_cache_backup(tmp_path):
    service, grid, _, values = sample_grid(tmp_path / "root")
    (original,) = service.run([grid], values)
    create_backup(tmp_path / "root", tmp_path / "before")
    record = service.history.get(original.run_id)
    # Remove only the generated temporary fixture NPZ. Simulates loss of that one cache.
    Path(record["output_path"]).unlink()
    (new,) = service.run([grid], values)
    recovered = service.history.get(new.run_id)
    assert recovered["result_hash"] == record["result_hash"]
    assert recovered["output_path"] == record["output_path"]
    assert recovered["output_sha256"] != record["output_sha256"]
    with pytest.raises(ValueError, match="缓存校验失败"):
        HistoryService(service.history, service.cache).open_result(original.run_id)
    with pytest.raises(StorageError, match="checksum does not match"):
        create_backup(tmp_path / "root", tmp_path / "after")


def test_005_daily_flux_sources(tmp_path):
    result, _ = gfz_fixture(tmp_path)
    trace = next(t for t in result.provenance if t.parameter == "F10.7")
    assert trace.time_tags.item().date().isoformat() == "2024-12-31"
    tags = {tag for s in trace.sources for tag in s.source_time_tags}
    assert len(tags) == 81
    assert "F10.7 驱动：临时" in result.quality_warnings()
    assert all(
        "definitive" in s.quality_flags
        for s in trace.sources
        if trace.time_tags.item() in s.source_time_tags
    )


def test_006_predicted_flag():
    req = sampling(quality_policy=QualityPolicy(allow_predicted=False))
    values = manual(MSIS_REQUIREMENTS[:3])
    item = values["F10.7"]
    values["F10.7"] = ManualValue(
        item.values,
        item.unit,
        item.time_tags,
        SourceRecord("fixture", "forecast", quality_flags=("predicted",)),
    )
    drivers = DriverResolver({}).resolve(Nrlmsis21().get_metadata(), req, values)
    assert drivers.quality_warnings() == ("F10.7 驱动：预报",)


def test_007_precision():
    stamp = "2025-01-01T12:00:00.0000001"
    req = sampling(time=stamp + "Z")
    assert req.time_utc.item() == STAMP
    with pytest.raises(ValueError, match="microsecond"):
        sampling(time=np.datetime64(stamp))
    adapter = Nrlmsis21()
    resolved = DriverResolver({}).resolve(
        adapter.get_metadata(), req, manual(MSIS_REQUIREMENTS[:3])
    )
    assert adapter.validate_inputs(req, resolved).allowed


def test_008_map_asset(tmp_path, monkeypatch):
    import cartopy

    from thermodensity.visualization.density_map import draw_map

    directory = tmp_path / "shapefiles/natural_earth/physical"
    directory.mkdir(parents=True)
    for ext in ("shp", "shx", "dbf"):
        (directory / f"ne_110m_coastline.{ext}").write_bytes(b"synthetic incomplete map")
    monkeypatch.setitem(cartopy.config, "pre_existing_data_dir", tmp_path)
    service, grid, _, values = sample_grid(tmp_path / "root")
    (field,) = service.run([grid], values)
    # Reader implementations depend on Cartopy's installed I/O backend.
    with pytest.raises(Exception) as exc:
        draw_map(grid, [field])
    print("coastline reader:", type(exc.value).__name__, str(exc.value))


def test_010_grid_tolerance():
    assert 2e-12 == pytest.approx(1.5e-12, rel=1e-6)
    assert 2e-12 != pytest.approx(1.5e-12, rel=1e-6, abs=0)


def test_011_logging(tmp_path):
    from thermodensity.models.base import ModelMetadata, ModelStatus, ValidationReport

    class Probe:
        def get_metadata(self):
            return ModelMetadata(
                "fixture",
                "Fixture",
                "1",
                None,
                "",
                "",
                (0, 1000),
                (),
                frozenset({DriverMode.MANUAL}),
                status=ModelStatus.EXPERIMENTAL,
            )

        def validate_inputs(self, request, drivers):
            return ValidationReport()

        def calculate(self, request, drivers):
            from thermodensity.core.schemas import DensityField

            return DensityField(request, "1", 1e-12)

    a = ModelService.from_config(data_root=tmp_path / "A")
    a.registry = ModelRegistry([Probe()])
    ModelService.from_config(data_root=tmp_path / "B")
    field = a.run(sampling("fixture"))
    assert a.history.get(field.run_id)["status"] == "success"
    assert field.run_id not in (tmp_path / "A/logs/model.log").read_text()
    assert field.run_id in (tmp_path / "B/logs/model.log").read_text()


def test_012_history_open_guard(tmp_path):
    from thermodensity.models.base import ModelMetadata, ModelStatus, ValidationReport

    class Broken:
        def get_metadata(self):
            return ModelMetadata(
                "broken",
                "Broken",
                "1",
                None,
                "",
                "",
                (0, 1000),
                (),
                frozenset({DriverMode.MANUAL}),
                status=ModelStatus.EXPERIMENTAL,
            )

        def validate_inputs(self, request, drivers):
            return ValidationReport()

        def calculate(self, request, drivers):
            raise RuntimeError("synthetic failure")

    root = tmp_path / "root"
    database = root / "db" / "thermodensity.duckdb"
    initialize_database(database)
    repository = ModelRunRepository(database)
    models = ModelService(ModelRegistry([Broken()]), DriverResolver({}), repository)
    simulation = SimulationService(models, root)
    with pytest.raises(RuntimeError):
        models.run(sampling("broken"))
    (row,) = repository.list_runs()
    assert row["status"] == "failed"
    history = HistoryService(repository, simulation.cache)
    with pytest.raises(ValueError, match="没有可打开或重跑的全球网格"):
        history.open_result(row["run_id"])


def test_013_cli_retry(tmp_path, monkeypatch, capsys):
    from thermodensity.app.data_cli import main
    from thermodensity.models.drivers.jb2008 import SOLAR_PRODUCT

    monkeypatch.setenv("THERMODENSITY_DATA_ROOT", str(tmp_path))
    repo = ObservationRepository(tmp_path / "db/thermodensity.duckdb")
    job = repo.start_job(SOLAR_PRODUCT, TimeWindow(STAMP, STAMP + DAY), STAMP)
    repo.fail_job(job, STAMP, 1, "synthetic fixture")
    assert main(["retry", str(job)]) == 2
    assert "Unregistered data product jb2008/SOLFSMY.TXT" in capsys.readouterr().err


def test_014_fractional_correction():
    req = sampling("jb2008")
    values = manual(JB_REQUIREMENTS)
    values["dTc"] = ManualValue(10.5, "K", STAMP)
    adapter = Jb2008()
    result = DriverResolver({}).resolve(adapter.get_metadata(), req, values)
    assert adapter.validate_inputs(req, result).allowed and result.values["dTc"] == 10.5


def test_science_controls(monkeypatch):
    from thermodensity.models import jb2008
    from thermodensity.models.drivers.database import IndexedValues
    from thermodensity.models.drivers.jb2008 import assemble, wanted_samples
    from thermodensity.models.drivers.nrlmsis_database import history_columns
    from thermodensity.models.nrlmsis21 import ap_bins, flux_window

    # Analytic synthetic controls. No third-party atmospheric kernel is called.
    stamp = parse_utc("2024-12-31T23:30:00Z")
    req = sampling("jb2008", time=stamp, driver_mode="database")
    tags = wanted_samples(req)
    assert [next(iter(tags[name])).day for name in ("F10.7", "S10.7", "M10.7", "Y10.7")] == [
        30,
        30,
        29,
        26,
    ]
    h0, h1 = sorted(tags["dTc"])
    assert h1 == datetime(2025, 1, 1, tzinfo=UTC)
    sources = (SourceRecord("audit", "synthetic"),)
    data = {
        name: IndexedValues(dict.fromkeys(times, 140.0), sources) for name, times in tags.items()
    }
    data["dTc"] = IndexedValues({h0: 10.0, h1: 15.0}, sources)
    adapter = Jb2008()
    drivers = assemble(req, adapter.get_metadata(), "fixture", data, "partial")
    assert drivers.values["dTc"] == 13
    args = []

    def kernel(*inputs):
        args.append(inputs)
        return (900.0, 800.0), 1e-12

    monkeypatch.setattr(jb2008, "_load_kernel", lambda: kernel)
    field = adapter.calculate(req, drivers)
    assert args[0][1] == 366 + 23.5 / 24 and args[0][-1] == 13
    assert (field.temperature_k, field.exospheric_temperature_k) == (800, 900)
    assert field.density_kg_m3 == 1e-12
    mjd, doy, _, sidereal = jb2008._geometry(datetime(2000, 1, 1, 12, tzinfo=UTC))
    assert (mjd, doy) == (51544.5, 1.5)
    assert abs(np.rad2deg(sidereal) - 280.46061837) < 1e-7
    assert (
        len(flux_window(stamp)) == 81
        and (ap_bins(stamp)[0] - ap_bins(stamp)[-1]).total_seconds() == 57 * 3600
    )
    assert history_columns(list(range(20))) == (0, 1, 2, 3, 7.5, 15.5)
    assert [d.values.item() for d in compare_density([1e-12], [1e-11])] == [-9e-12, -90, -1]


def test_009_child_reaches_real_adapter(tmp_path):
    import subprocess
    import sys

    actor = runpy.run_path(str(ROOT / "tests/integration/test_workspace_processes.py"))[
        "_GRID_ACTOR"
    ]
    # Stop at the public wrapper boundary before any third-party model calculation.
    stop = (
        "import pymsis\n"
        "def sentinel(*args, **kwargs):\n"
        "    raise RuntimeError('audit: real pymsis call intercepted')\n"
        "pymsis.calculate = sentinel\n"
    )
    child = subprocess.run(
        [sys.executable, "-c", stop + actor, str(tmp_path), "run"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert child.returncode != 0
    assert "RuntimeError: audit: real pymsis call intercepted" in child.stderr


def test_nrl_adapter_io(monkeypatch):
    import pymsis

    from thermodensity.models import nrlmsis21

    req = sampling(
        latitude=[-45, 60],
        longitude=[179, -179],
        chunk_size=1,
        model_options={"geomagnetic_activity": "storm"},
    )
    inputs = manual(MSIS_REQUIREMENTS)
    tags = inputs["ap_history"].time_tags
    inputs["ap_history"] = ManualValue([1, 2, 3, 4, 5, 6], "index", tags)
    adapter = Nrlmsis21()
    drivers = DriverResolver({}).resolve(adapter.get_metadata(), req, inputs)
    calls = []

    def wrapper(dates, lons, lats, alts, **kwargs):
        calls.append((dates[0], lons[0], lats[0], alts[0]))
        assert kwargs["version"] == "2.1" and kwargs["geomagnetic_activity"] == -1
        assert kwargs["aps"].tolist() == [[8, 1, 2, 3, 4, 5, 6]]
        # Columns follow the installed public Variable enum and its documented SI output.
        row = np.arange(11, dtype=float)
        row[0], row[10] = 3e-12, 850
        return row[None, :]

    monkeypatch.setattr(nrlmsis21.pymsis, "calculate", wrapper)
    field = adapter.calculate(req, drivers)
    assert [p[1:] for p in calls] == [(179, -45, 400), (-179, 60, 400)]
    assert all(p[0] == np.datetime64("2025-01-01T12:00:00") for p in calls)
    assert field.density_kg_m3.tolist() == [3e-12, 3e-12]
    assert field.temperature_k.tolist() == [850, 850]
    assert field.species_number_density["He"].tolist() == [int(pymsis.Variable.HE)] * 2
