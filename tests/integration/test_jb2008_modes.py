from datetime import UTC, datetime, timedelta

import httpx
import numpy as np
import pytest

from thermodensity.core.exceptions import DriverError
from thermodensity.data.providers.jb2008_drivers import JB2008DriverProvider
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService, SyncPolicy
from thermodensity.data.types import TimeWindow, parse_utc
from thermodensity.models.drivers.jb2008_automatic import Jb2008AutomaticProvider
from thermodensity.services import model_service
from thermodensity.services.model_service import ModelService

pytestmark = pytest.mark.native_model

POINT = dict(
    model="jb2008", time="2025-01-01T23:30:00Z", altitude_km=400, latitude=53.5, longitude=122.3
)


def responses(*, last_day=True):
    start = datetime(2024, 12, 27, tzinfo=UTC)
    solar = ["# F10, S10, M10, Y10 data release 8_1_0 (fixture)"]
    dtc = []
    for i in range(7):
        day = start + timedelta(days=i)
        doy = day.timetuple().tm_yday
        jd = 2440588 + (day - datetime(1970, 1, 1, tzinfo=UTC)).days
        values = " ".join(str(100 + 10 * j + i) for j in range(8))
        solar.append(f"{day.year} {doy} {jd}.0 {values} 1111")
        if last_day or doy != 2:
            dtc.append(f"DTC {day.year} {doy} " + " ".join(str(i * 10 + j) for j in range(24)))
    return {"SOLFSMY.TXT": "\n".join(solar), "DTCFILE.TXT": "\n".join(dtc)}


def test_automatic_source_is_atomic_reusable_and_independent_of_db(monkeypatch, tmp_path):
    requests = []
    state = {"broken": False, "files": responses()}

    def remote(request):
        name = request.url.path.rsplit("/", 1)[-1]
        requests.append(name)
        if state["broken"] and name == "DTCFILE.TXT":
            return httpx.Response(503)
        return httpx.Response(200, text=state["files"][name])

    def provider(settings):
        return Jb2008AutomaticProvider(
            settings, client_factory=lambda: httpx.Client(transport=httpx.MockTransport(remote))
        )

    monkeypatch.setattr(model_service, "Jb2008AutomaticProvider", provider)
    monkeypatch.setenv("THERMODENSITY_SYNC_MAX_ATTEMPTS", "1")
    monkeypatch.setenv("THERMODENSITY_SYNC_MIN_REQUEST_INTERVAL_SECONDS", "0")
    service = ModelService.from_config(data_root=tmp_path)
    result = service.calculate(**POINT)
    batch = service.calculate(
        **(POINT | {"longitude": [122.3, -18]}),
        chunk_size=1,
    )
    np.testing.assert_allclose(result.density_kg_m3, batch.density_kg_m3[0], rtol=1e-12)
    assert requests == ["SOLFSMY.TXT", "DTCFILE.TXT"]
    manifest = tmp_path / "cache" / "jb2008" / "snapshots.json"
    before = manifest.read_bytes()
    run = service.history.get(result.run_id)
    values = {row["parameter"]: row["actual_driver_values"] for row in run["inputs"]}
    assert values == {
        "F10.7": 104,
        "F10.7_81d": 114,
        "S10.7": 124,
        "S10.7_81d": 134,
        "M10.7": 143,
        "M10.7_81d": 153,
        "Y10.7": 160,
        "Y10.7_81d": 170,
        "dTc": 67,
    }
    dtc = next(row for row in run["inputs"] if row["parameter"] == "dTc")["source_records"][0]
    assert dtc["interpolation_status"] == "model_linear"
    assert len(dtc["source_time_tags"]) == 2
    assert dtc["file_hash"] in dtc["source_file"]
    with pytest.raises(DriverError, match="Database jb2008/SOLFSMY"):
        service.calculate(**POINT, driver_mode="database")
    assert requests == ["SOLFSMY.TXT", "DTCFILE.TXT"]
    state["broken"] = True
    with pytest.raises(DriverError, match="503"):
        service.calculate(**(POINT | {"time": "2030-01-01T12:00:00Z"}))
    assert manifest.read_bytes() == before
    assert service.calculate(**POINT).density_kg_m3 == result.density_kg_m3


def test_database_uses_exact_set_rows_and_requires_next_hour(tmp_path):
    repo = ObservationRepository(tmp_path / "db" / "thermodensity.duckdb")
    upstream = JB2008DriverProvider()
    files = responses(last_day=False)

    def remote(request):
        return httpx.Response(200, text=files[request.url.path.rsplit("/", 1)[-1]])

    span = TimeWindow(parse_utc("2024-12-27T00:00:00Z"), parse_utc("2025-01-03T00:00:00Z"))
    service = ModelService.from_config(data_root=tmp_path)
    with httpx.Client(transport=httpx.MockTransport(remote)) as client:
        sync = DataSynchronizationService(
            repo, tmp_path, client, (upstream,), policy=SyncPolicy(min_request_interval=0)
        )
        for item in upstream.products:
            sync.manual_update(item.source, item.product_id, span)
        with pytest.raises(DriverError, match="missing 1 dTc"):
            service.calculate(**POINT, driver_mode="database")
        files.update(responses())
        sync.manual_update("jb2008", "DTCFILE.TXT", span)
    output = service.calculate(**POINT, driver_mode="database")
    run = service.history.get(output.run_id)
    assert run["provider_id"] == "duckdb-set"
    assert run["provenance_status"] == "complete"
    assert all(row["source_records"][0]["observation_revision_ids"] for row in run["inputs"])
