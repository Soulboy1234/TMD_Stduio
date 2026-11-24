import csv
import io
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from urllib.error import URLError

import httpx
import numpy as np
import pymsis
import pytest
from pymsis import utils

from thermodensity.core.exceptions import DriverError, ModelError
from thermodensity.core.schemas import QualityPolicy
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.data.synchronization import DataSynchronizationService, SyncPolicy
from thermodensity.data.types import TimeWindow, parse_utc
from thermodensity.services import model_service
from thermodensity.services.data_service import DataService
from thermodensity.services.model_service import ModelService

POINT = dict(
    model="nrlmsis21", time="2025-01-01T12:00:00Z", altitude_km=400, latitude=53.5, longitude=122.3
)


def celestrak_csv(*, bad_flux=False):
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
        flux = 500 if bad_flux and i == 39 else 120 + i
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


def test_automatic_network_and_native_substitution_fail_closed(monkeypatch, tmp_path):
    cache = native_cache(monkeypatch, tmp_path)

    def broken(url):
        raise URLError("offline")

    monkeypatch.setattr(utils.urllib.request, "urlopen", broken)
    service = ModelService.from_config(data_root=tmp_path / "data")
    with pytest.raises(DriverError, match="offline") as error:
        service.calculate(**POINT)
    assert service.history.get(error.value.run_id)["driver_mode"] == "automatic"
    assert not cache.exists()
    cache.write_bytes(celestrak_csv(bad_flux=True))
    with pytest.raises(DriverError, match="substitution"):
        service.calculate(**POINT)
    with pytest.raises(ModelError, match="requires"):
        service.calculate(**(POINT | {"altitude_km": 1100}))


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
