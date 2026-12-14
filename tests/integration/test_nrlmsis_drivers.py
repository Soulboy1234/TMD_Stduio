import csv
import io
import json
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from urllib.error import URLError

import httpx
import numpy as np
import pymsis
import pytest
import xarray as xr
from pymsis import utils

from thermodensity.core.exceptions import DriverError, ModelError
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.schemas import DensityField, DriverMode, QualityPolicy, SimulationRequest
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.data.repositories.model_runs import ModelRunRepository
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService, SyncPolicy
from thermodensity.data.types import TimeWindow, parse_utc
from thermodensity.export.netcdf import write_netcdf
from thermodensity.models.drivers.database import DatabaseDriverReader
from thermodensity.models.drivers.nrlmsis_database import NrlmsisDatabaseProvider
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.nrlmsis21 import Nrlmsis21
from thermodensity.models.registry import ModelRegistry
from thermodensity.services import model_service
from thermodensity.services.data_service import DataService
from thermodensity.services.export_service import GridExportService
from thermodensity.services.model_service import ModelService
from thermodensity.services.simulation_service import SimulationService

POINT = dict(
    model="nrlmsis21", time="2025-01-01T12:00:00Z", altitude_km=400, latitude=53.5, longitude=122.3
)


def celestrak_csv(*, bad_flux=False, missing_flux=False):
    stream = io.StringIO()
    writer = csv.writer(stream)
    columns = [
        "DATE",
        *[f"spare{i}" for i in range(1, 12)],
        *[f"AP{i}" for i in range(1, 9)],
        "AP_AVG",
        "CP",
        "C9",
        "ISN",
        "F10.7_OBS",
        "F10.7_ADJ",
        "F10.7_DATA_TYPE",
        "F10.7_OBS_CENTER81",
    ]
    writer.writerow(columns)
    for i in range(81):
        day = datetime(2024, 11, 22, tzinfo=UTC) + timedelta(days=i)
        if i == 39 and missing_flux:
            flux = -1
        elif i == 39 and bad_flux:
            flux = 500
        else:
            flux = 120 + i
        writer.writerow([day.date(), *[1] * 11, *range(1, 9), 5, 0, 0, 0, flux, 1, "OBS", 160])
    return stream.getvalue().encode()


def native_cache(monkeypatch, tmp_path):
    cache = tmp_path / "SW-All.csv"
    monkeypatch.delenv("PYMSIS_SPACE_WEATHER_FILE", raising=False)
    monkeypatch.setattr(utils, "_F107_AP_DEFAULT_FILE", cache)
    monkeypatch.setattr(utils, "_SPACE_WEATHER", utils._SpaceWeatherState(cache))
    monkeypatch.setattr(pymsis, "__file__", str(tmp_path / "__init__.py"))
    return cache


@pytest.mark.native_model
def test_automatic_calls_native_download_then_uses_cache(monkeypatch, tmp_path):
    cache = native_cache(monkeypatch, tmp_path)
    requests = []

    def fetch(url):
        requests.append(url)
        return io.BytesIO(celestrak_csv())

    monkeypatch.setattr(utils.urllib.request, "urlopen", fetch)
    service = ModelService.from_config(data_root=tmp_path / "data")
    result = service.calculate(**POINT)
    assert result.density_kg_m3 == pytest.approx(2.6322582698523712e-12, rel=1e-5, abs=0)
    batch = service.calculate(**(POINT | {"longitude": [[122.3, 33], [44, 55]]}), chunk_size=2)
    np.testing.assert_allclose(batch.density_kg_m3[0, 0], result.density_kg_m3, rtol=1e-7)
    assert len(requests) == 1 and cache.exists()
    record = service.history.get(result.run_id)
    values = {row["parameter"]: row["actual_driver_values"] for row in record["inputs"]}
    assert values == {"F10.7": 159, "F10.7_81d": 160, "Ap": 5, "ap_history": [5, 4, 3, 2, 4.5, 4.5]}
    assert record["provider_id"] == "pymsis-native"
    model_log = tmp_path / "data" / "logs" / "model.log"
    assert f"task_id={result.run_id}" in model_log.read_text()
    assert record["provenance_status"] == "partial"
    source = record["inputs"][0]["source_records"][0]
    assert source["source_url"] == requests[0] and len(source["file_hash"]) == 64


@pytest.mark.native_model
def test_overview_reports_only_flagged_native_drivers(monkeypatch, tmp_path):
    cache = native_cache(monkeypatch, tmp_path)
    rows = celestrak_csv().splitlines()
    # These synthetic rows contribute only to the centered 81-day F10.7 average.
    rows[1] = rows[1].replace(b"OBS", b"INT")
    rows[2] = rows[2].replace(b"OBS", b"PRD")
    cache.write_bytes(b"\n".join(rows) + b"\n")
    service = ModelService.from_config(data_root=tmp_path / "data")
    with pytest.raises(DriverError, match="policy rejected"):
        service.calculate(**POINT)
    result = service.calculate(
        **POINT, quality_policy=QualityPolicy(allow_predicted=True, allow_interpolated=True)
    )
    recent = service.history.list_runs()
    assert str(recent[0]["run_id"]) == result.run_id
    assert recent[0]["warnings"] == ["F10.7_81d 驱动：插值、预报"]
    assert recent[1]["status"] == "failed" and recent[1]["warnings"] == []


def test_automatic_network_failure_stays_closed(monkeypatch, tmp_path):
    cache = native_cache(monkeypatch, tmp_path)

    def broken(url):
        raise URLError("offline")

    monkeypatch.setattr(utils.urllib.request, "urlopen", broken)
    service = ModelService.from_config(data_root=tmp_path / "data")
    with pytest.raises(DriverError, match="offline") as error:
        service.calculate(**POINT)
    assert service.history.get(error.value.run_id)["driver_mode"] == "automatic"
    assert not cache.exists()


@pytest.mark.parametrize(
    "kernel", ["synthetic", pytest.param("native", marks=pytest.mark.native_model)]
)
def test_automatic_accepts_only_the_published_radio_burst_replacement(
    monkeypatch, tmp_path, kernel
):
    if kernel == "synthetic":
        # Exercise the installed CSV reader and real driver checks up to the
        # numerical kernel. The native case runs with the same assertions.
        def fake_msis(dates, *args, **kwargs):
            np.testing.assert_array_equal(kwargs["f107s"], [160])
            output = np.ones((len(dates), len(pymsis.Variable)))
            output[:, pymsis.Variable.MASS_DENSITY] = 1e-12
            output[:, pymsis.Variable.TEMPERATURE] = 1000
            return output

        monkeypatch.setattr(pymsis, "calculate", fake_msis)
    cache = native_cache(monkeypatch, tmp_path)
    cache.write_bytes(celestrak_csv(bad_flux=True))
    service = ModelService.from_config(data_root=tmp_path / "data")
    result = service.calculate(**POINT)
    record = service.history.get(result.run_id)
    inputs = {row["parameter"]: row for row in record["inputs"]}
    assert inputs["F10.7"]["actual_driver_values"] == 160
    source = inputs["F10.7"]["source_records"][0]
    assert source["interpolation_status"] == "substituted"
    assert "substituted" in source["quality_flags"]
    assert record["calculation_metadata"]["warnings"] == ["F10.7 驱动：射电暴替换"]
    with pytest.raises(ModelError, match="requires"):
        service.calculate(**(POINT | {"altitude_km": 1100}))


def test_automatic_rejects_unpublished_radio_burst_values(monkeypatch, tmp_path):
    cache = native_cache(monkeypatch, tmp_path)
    cache.write_bytes(celestrak_csv(bad_flux=True))
    original = utils.get_f107_ap

    def tampered(dates, interpolate=False):
        flux, average, ap = original(dates, interpolate)
        return np.full_like(flux, 150.0), average, ap

    monkeypatch.setattr(utils, "get_f107_ap", tampered)
    service = ModelService.from_config(data_root=tmp_path / "data")
    with pytest.raises(DriverError, match="disagrees with the cache"):
        service.calculate(**POINT)


@pytest.mark.native_model
def test_automatic_upstream_interpolation_still_needs_the_policy(monkeypatch, tmp_path):
    cache = native_cache(monkeypatch, tmp_path)
    rows = celestrak_csv().splitlines()
    rows[40] = rows[40].replace(b"OBS", b"INT")  # 2024-12-31, the F10.7 driver for 2025-01-01
    cache.write_bytes(b"\n".join(rows) + b"\n")
    service = ModelService.from_config(data_root=tmp_path / "data")
    with pytest.raises(DriverError, match=r"rejected F10\.7 .*marks as interpolated"):
        service.calculate(**POINT)
    accepted = service.calculate(**POINT, quality_policy=QualityPolicy(allow_interpolated=True))
    warnings = service.history.get(accepted.run_id)["calculation_metadata"]["warnings"]
    assert "F10.7 驱动：插值" in warnings


@pytest.mark.native_model
def test_automatic_series_advances_through_a_substituted_day(monkeypatch, tmp_path):
    cache = native_cache(monkeypatch, tmp_path)
    cache.write_bytes(celestrak_csv(bad_flux=True))
    service = ModelService.from_config(data_root=tmp_path / "data")
    times = ["2024-12-30T12:00:00Z", "2024-12-31T12:00:00Z", "2025-01-01T00:00:00Z"]
    result = service.calculate(**(POINT | {"time": times}))
    assert result.density_kg_m3.shape == (3,)
    row = service.history.get(result.run_id)
    values = {item["parameter"]: item["actual_driver_values"] for item in row["inputs"]}
    assert values["F10.7"] == [157, 158, 160]
    assert row["calculation_metadata"]["warnings"] == ["F10.7 驱动：射电暴替换"]


@pytest.mark.native_model
def test_automatic_missing_flux_stays_closed_when_interpolation_is_allowed(monkeypatch, tmp_path):
    cache = native_cache(monkeypatch, tmp_path)
    cache.write_bytes(celestrak_csv(missing_flux=True))
    service = ModelService.from_config(data_root=tmp_path / "data")
    with pytest.raises(DriverError, match="no observed flux"):
        service.calculate(**POINT, quality_policy=QualityPolicy(allow_interpolated=True))


@pytest.mark.native_model
def test_database_fills_exact_windows_and_offline_reuses_rows(monkeypatch, tmp_path):
    requests = []
    mode = {"fail": False}
    repositories = []

    def fetch(request):
        queries = request.url.params
        name = queries["index"]
        if mode["fail"]:
            return httpx.Response(503)
        start = parse_utc(queries["start"])
        end = parse_utc(queries["end"])
        requests.append((name, start, end))
        step = timedelta(hours=3 if name == "ap" else 24)
        times = [start + step * i for i in range((end - start) // step + 1)]
        baseline = datetime(2024, 11, 22, tzinfo=UTC)
        values = (
            [120 + (stamp - baseline).days for stamp in times]
            if name == "Fobs"
            else [stamp.hour // 3 + 1 if name == "ap" else 5 for stamp in times]
        )
        data = {"datetime": [stamp.isoformat() for stamp in times], name: values}
        if name != "Fobs":
            data[f"{name}status"] = ["def"] * len(times)
        return httpx.Response(200, json=data)

    @contextmanager
    def sync(settings, repo):
        repositories.append(repo)
        with httpx.Client(transport=httpx.MockTransport(fetch)) as client:
            yield DataSynchronizationService(
                repo,
                settings.data_root,
                client,
                (GfzProvider(),),
                policy=SyncPolicy(max_attempts=1, min_request_interval=0),
            )

    monkeypatch.setattr(model_service, "gfz_sync", sync)
    service = ModelService.from_config(data_root=tmp_path)
    with pytest.raises(DriverError, match="missing 81"):
        service.calculate(**POINT, driver_mode="database", synchronize=False)
    result = service.calculate(**POINT, driver_mode="database")
    assert result.density_kg_m3 == pytest.approx(2.6322582698523712e-12, rel=1e-5, abs=0)
    assert len(requests) == 5  # three flux chunks, then daily Ap and the 20 bins
    row = service.history.get(result.run_id)
    values = {item["parameter"]: item["actual_driver_values"] for item in row["inputs"]}
    assert values == {"F10.7": 159, "F10.7_81d": 160, "Ap": 5, "ap_history": [5, 4, 3, 2, 4.5, 4.5]}
    assert row["provider_id"] == "duckdb-gfz"
    repeat = service.calculate(**POINT, driver_mode="database", synchronize=False)
    assert repeat.density_kg_m3 == result.density_kg_m3
    assert len(requests) == 5
    mode["fail"] = True
    with pytest.raises(DriverError, match="503"):
        service.calculate(**(POINT | {"time": "2025-03-01T00:00:00Z"}), driver_mode="database")
    data = DataService(repositories[0]).query_dataframe(
        TimeWindow(parse_utc("2024-11-22T00:00:00Z"), parse_utc("2025-05-01T00:00:00Z")),
        source="gfz",
    )
    assert len(data) == 102


@pytest.mark.native_model
def test_explicit_model_option_selects_daily_ap(monkeypatch, tmp_path):
    cache = native_cache(monkeypatch, tmp_path)
    cache.write_bytes(celestrak_csv())
    service = ModelService.from_config(data_root=tmp_path / "data")
    daily = service.calculate(**POINT, model_options={"geomagnetic_activity": "daily"})
    storm = service.calculate(**POINT, model_options={"geomagnetic_activity": "storm"})
    assert daily.calculation_metadata["geomagnetic_activity"] == 1
    assert storm.calculation_metadata["geomagnetic_activity"] == -1
    assert daily.density_kg_m3 != storm.density_kg_m3
    assert len(service.history.get(daily.run_id)["inputs"]) == 3
    assert service.history.get(storm.run_id)["request"]["model_options"] == {
        "geomagnetic_activity": "storm"
    }
    with pytest.raises(ModelError, match="geomagnetic_activity"):
        service.calculate(**POINT, model_options={"geomagnetic_activity": "other"})


@pytest.mark.parametrize("refresh_result", ["http_503", "empty_200"])
@pytest.mark.parametrize("interpolation", ["step", "linear"])
def test_database_refresh_must_not_silently_use_stale_samples(
    tmp_path, refresh_result, interpolation
):
    stamp = parse_utc("2025-01-01T12:00:00Z")
    clock = [stamp]
    phase = ["seed"]
    requests = []

    def fetch(request):
        requests.append(str(request.url))
        key = request.url.params["index"]
        if phase[0] == "refresh" and refresh_result == "http_503":
            return httpx.Response(503)
        if phase[0] == "refresh" and refresh_result == "empty_200":
            return httpx.Response(200, json={"datetime": [], key: [], "status": []})
        start, end = map(parse_utc, (request.url.params["start"], request.url.params["end"]))
        step = timedelta(hours=3) if key == "ap" else timedelta(days=1)
        times = [start + i * step for i in range((end - start) // step + 1)]
        return httpx.Response(
            200,
            json={
                "datetime": [time.isoformat() for time in times],
                key: [120 if key == "Fobs" else 8 for _ in times],
                "status": ["pre" if time.date() == stamp.date() else "def" for time in times],
            },
        )

    root = tmp_path / refresh_result
    repository = ObservationRepository(root / "db" / "thermodensity.duckdb")

    @contextmanager
    def sync():
        with httpx.Client(transport=httpx.MockTransport(fetch)) as client:
            yield DataSynchronizationService(
                repository,
                root,
                client,
                (GfzProvider(),),
                now=lambda: clock[0],
                policy=SyncPolicy(max_attempts=1, min_request_interval=0),
            )

    provider = NrlmsisDatabaseProvider(DatabaseDriverReader(DataService(repository), sync))
    resolver = DriverResolver({("nrlmsis21", DriverMode.DATABASE): provider})
    metadata = Nrlmsis21().get_metadata()

    def sampling(**changes):
        return SimulationRequest(
            model="nrlmsis21",
            time=stamp,
            altitude_km=400,
            latitude=0,
            longitude=0,
            driver_mode="database",
            model_options={"geomagnetic_activity": "daily"},
            **changes,
        )

    initial = resolver.resolve(metadata, sampling())
    daily_flux = next(trace for trace in initial.provenance if trace.parameter == "F10.7")
    average_flux = next(trace for trace in initial.provenance if trace.parameter == "F10.7_81d")
    assert {tag for source in daily_flux.sources for tag in source.source_time_tags} == {
        parse_utc("2024-12-31T00:00:00Z")
    }
    assert len({tag for source in average_flux.sources for tag in source.source_time_tags}) == 81
    assert "F10.7 驱动：临时" not in initial.quality_warnings()
    assert "F10.7_81d 驱动：临时" in initial.quality_warnings()
    assert all(
        source.refresh_status == "fresh" for trace in initial.provenance for source in trace.sources
    )
    if interpolation == "linear":
        # Seed the extra right endpoints before simulating a refresh outage.
        resolver.resolve(metadata, sampling(driver_interpolation="linear"))
    phase[0] = "refresh"
    clock[0] += timedelta(days=2)
    with pytest.raises(DriverError, match=r"stale F10.7.*2025-01-01.*刷新错误"):
        resolver.resolve(metadata, sampling())

    allowed = resolver.resolve(metadata, sampling(quality_policy=QualityPolicy(allow_stale=True)))
    stale = [
        source
        for trace in allowed.provenance
        for source in trace.sources
        if "stale" in source.quality_flags
    ]
    assert stale and all(source.affected_time_windows for source in stale)
    assert all(source.last_success_at_utc is not None for source in stale)
    assert all(source.refresh_error for source in stale)
    assert any("刷新后仍过期" in warning for warning in allowed.quality_warnings())

    before = len(requests)
    offline = resolver.resolve(metadata, sampling(synchronize=False))
    assert len(requests) == before
    assert all(
        "stale" not in source.quality_flags
        for trace in offline.provenance
        for source in trace.sources
    )

    assert all(
        source.refresh_status == "not_checked"
        for trace in offline.provenance
        for source in trace.sources
    )

    class SyntheticNrlmsis:
        def get_metadata(self):
            return metadata

        def validate_inputs(self, request, drivers):
            return Nrlmsis21().validate_inputs(request, drivers)

        def calculate(self, request, drivers):
            return DensityField(request, metadata.model_version, np.full(request.shape, 1e-12))

    models = ModelService(
        ModelRegistry([SyntheticNrlmsis()]),
        resolver,
        ModelRunRepository(repository.database_path),
    )
    simulation = SimulationService(models, root)
    grid = GridRequest(
        "nrlmsis21",
        stamp,
        400,
        GlobalGrid(5),
        driver_mode="database",
        driver_interpolation=interpolation,
        quality_policy=QualityPolicy(allow_stale=True),
        model_options={"geomagnetic_activity": "daily"},
    )
    (field,) = simulation.run([grid])
    record = simulation.history.get(field.run_id)
    persisted = [
        source
        for item in record["inputs"]
        for source in item["source_records"]
        if "stale" in source["quality_flags"]
    ]
    assert persisted and all(source["refresh_error"] for source in persisted)
    export_request, export_metadata = GridExportService(simulation.history)._checked_run(field)
    netcdf = tmp_path / f"{refresh_result}.nc"
    write_netcdf(netcdf, export_request, field, export_metadata)
    with xr.open_dataset(netcdf, engine="h5netcdf") as dataset:
        exported = json.loads(dataset.source_metadata.item())
    exported_sources = [
        source
        for item in exported
        for source in item["source_records"]
        if "stale" in source["quality_flags"]
    ]
    assert exported_sources and all(source["affected_time_windows"] for source in exported_sources)
    assert all(s["refresh_status"] == "stale_after_refresh" for s in exported_sources)
    expected_status = "time_linear" if interpolation == "linear" else "none"
    for items in (record["inputs"], exported):
        assert {s["interpolation_status"] for item in items for s in item["source_records"]} == {
            expected_status
        }


def varying_ap_csv():
    """Same published columns as ``celestrak_csv`` but with a distinct ap per day."""
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(
        [
            "DATE",
            *[f"spare{i}" for i in range(1, 12)],
            *[f"AP{i}" for i in range(1, 9)],
            "AP_AVG",
            "CP",
            "C9",
            "ISN",
            "F10.7_OBS",
            "F10.7_ADJ",
            "F10.7_DATA_TYPE",
            "F10.7_OBS_CENTER81",
        ]
    )
    for i in range(81):
        day = datetime(2024, 11, 22, tzinfo=UTC) + timedelta(days=i)
        ap = (i % 8) + 1
        writer.writerow([day.date(), *[1] * 11, *([ap] * 8), 5, 0, 0, 0, 120 + i, 1, "OBS", 160])
    return stream.getvalue().encode()


@pytest.mark.native_model
def test_automatic_linear_drivers_blend_between_published_samples(monkeypatch, tmp_path):
    native_cache(monkeypatch, tmp_path)
    monkeypatch.setattr(utils.urllib.request, "urlopen", lambda url: io.BytesIO(varying_ap_csv()))
    service = ModelService.from_config(data_root=tmp_path / "data")
    times = ["2024-12-31T00:00:00Z", "2024-12-31T01:30:00Z", "2024-12-31T03:00:00Z"]
    common = dict(model="nrlmsis21", time=times, altitude_km=400, latitude=0, longitude=120)

    step = service.calculate(**common)
    linear = service.calculate(**common, driver_interpolation="linear")

    step_inputs = {row["parameter"]: row for row in service.history.get(step.run_id)["inputs"]}
    linear_record = service.history.get(linear.run_id)
    linear_inputs = {row["parameter"]: row for row in linear_record["inputs"]}

    # 2024-12-30 carries 158 sfu and 2024-12-31 159 sfu; 00:00 is the day boundary.
    assert step_inputs["F10.7"]["actual_driver_values"] == [158, 158, 158]
    assert linear_inputs["F10.7"]["actual_driver_values"][0] == 158
    assert linear_inputs["F10.7"]["actual_driver_values"][1] == pytest.approx(158.0625)
    assert linear_inputs["F10.7"]["actual_driver_values"][2] == pytest.approx(158.125)
    # 01:30 is halfway through the 00:00–03:00 bin, so every column is the mean of the
    # two bracketing published rows.
    published = step_inputs["ap_history"]["actual_driver_values"]
    assert linear_inputs["ap_history"]["actual_driver_values"][1] == pytest.approx(
        [0.5 * (start + end) for start, end in zip(published[0], published[2], strict=True)]
    )
    assert linear_inputs["ap_history"]["actual_driver_values"][0] == published[0]
    assert linear_inputs["ap_history"]["actual_driver_values"][2] == published[2]
    # Only the blended middle sample changes; the boundary sample is untouched.
    np.testing.assert_allclose(linear.density_kg_m3[0], step.density_kg_m3[0], rtol=1e-12, atol=0)
    assert not np.isclose(linear.density_kg_m3[1], step.density_kg_m3[1], rtol=1e-6, atol=0)
    assert linear_record["request"]["driver_interpolation"] == "linear"
    source = linear_inputs["F10.7"]["source_records"][0]
    assert source["interpolation_status"] == "time_linear"
    assert "linear time interpolation" in linear_inputs["F10.7"]["method"]
    assert "noninterpolated" in step_inputs["ap_history"]["method"]


def varying_bin_csv():
    """Published ap rising by 30 every 3 h, so a linear ramp has one constant slope."""
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(
        [
            "DATE",
            *[f"spare{i}" for i in range(1, 12)],
            *[f"AP{i}" for i in range(1, 9)],
            "AP_AVG",
            "CP",
            "C9",
            "ISN",
            "F10.7_OBS",
            "F10.7_ADJ",
            "F10.7_DATA_TYPE",
            "F10.7_OBS_CENTER81",
        ]
    )
    bins = [10, 40, 70, 100, 130, 160, 190, 220]
    for i in range(81):
        day = datetime(2024, 11, 22, tzinfo=UTC) + timedelta(days=i)
        writer.writerow([day.date(), *[1] * 11, *bins, 5, 0, 0, 0, 160, 1, "OBS", 160])
    return stream.getvalue().encode()


@pytest.mark.native_model
def test_automatic_linear_removes_the_three_hour_step(monkeypatch, tmp_path):
    cache = native_cache(monkeypatch, tmp_path)
    cache.write_bytes(varying_bin_csv())
    service = ModelService.from_config(data_root=tmp_path / "data")
    # 6 min samples across the 2024-12-31 03:00 boundary, where ap goes from 10 to 40.
    times = [
        "2024-12-31T02:42:00Z",
        "2024-12-31T02:48:00Z",
        "2024-12-31T02:54:00Z",
        "2024-12-31T03:00:00Z",
        "2024-12-31T03:06:00Z",
        "2024-12-31T03:12:00Z",
    ]
    common = dict(model="nrlmsis21", time=times, altitude_km=400, latitude=0, longitude=120)

    step = service.calculate(**common)
    linear = service.calculate(**common, driver_interpolation="linear")

    def current_bin(run_id: str) -> list[float]:
        inputs = {row["parameter"]: row for row in service.history.get(run_id)["inputs"]}
        return [row[0] for row in inputs["ap_history"]["actual_driver_values"]]

    step_bins = current_bin(step.run_id)
    linear_bins = current_bin(linear.run_id)
    # Step mode holds ap = 10 until 03:00 and then jumps to the published 40.
    np.testing.assert_allclose(step_bins, [10, 10, 10, 40, 40, 40], rtol=0, atol=1e-12)
    np.testing.assert_allclose(np.diff(step_bins), [0, 0, 30, 0, 0], rtol=0, atol=1e-12)
    # Linear mode ramps instead. 02:42 sits 0.9 of the way through the 00:00-03:00 bin,
    # and since ap rises by 30 per bin every further six minutes adds 1 ap unit, so the
    # 03:00 boundary no longer shows a jump.
    np.testing.assert_allclose(linear_bins[0], 10 + 0.9 * 30, rtol=0, atol=1e-9)
    np.testing.assert_allclose(np.diff(linear_bins), np.ones(5), rtol=0, atol=1e-9)
    # Exactly on the boundary both modes use the published sample, so they agree there;
    # six minutes earlier only the linear run has already moved most of the way.
    assert linear.density_kg_m3[3] == step.density_kg_m3[3]
    before = abs(np.log10(linear.density_kg_m3[2]) - np.log10(step.density_kg_m3[2]))
    assert before > 0.01  # several percent, from blending 29/30 of the way to ap = 40
    # The visible symptom: at the boundary step mode jumps, linear mode barely moves.
    step_change = np.abs(np.diff(np.log10(step.density_kg_m3)))
    linear_change = np.abs(np.diff(np.log10(linear.density_kg_m3)))
    assert step_change[2] > 3 * np.median(step_change)
    assert step_change[2] > 3 * linear_change[2]
