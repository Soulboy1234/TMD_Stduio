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


@pytest.mark.native_model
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


@pytest.mark.native_model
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


@pytest.fixture
def synthetic_set(tmp_path):
    """Same artificial SET rows as the end-to-end cases, no kernel or real HTTP."""
    from thermodensity.core.config import AppSettings
    from thermodensity.core.schemas import SimulationRequest
    from thermodensity.models.jb2008 import Jb2008

    files = responses()
    calls = []
    failures = []

    def send(request):
        name = request.url.path.split("/")[-1]
        calls.append(name)
        if failures:
            return httpx.Response(failures.pop(0))
        return httpx.Response(200, text=files[name])

    settings = AppSettings(
        data_root=tmp_path,
        sync_retry_backoff_seconds=0,
        sync_min_request_interval_seconds=0,
        sync_max_attempts=2,
    )
    provider = Jb2008AutomaticProvider(
        settings, client_factory=lambda: httpx.Client(transport=httpx.MockTransport(send))
    )
    return provider, SimulationRequest(**POINT), Jb2008().get_metadata(), calls, failures, files


def test_snapshot_retry_midnight_and_cache_integrity(synthetic_set, tmp_path):
    import json

    from thermodensity.models.drivers.jb2008 import DTC_PRODUCT, driver_windows

    provider, req, meta, calls, failures, _ = synthetic_set
    window = driver_windows(req)[DTC_PRODUCT]
    assert window.start == parse_utc("2025-01-01T23:00:00Z")
    assert window.end == parse_utc("2025-01-02T01:00:00Z")
    failures.append(503)
    result = provider.resolve(req, meta)
    assert calls == ["SOLFSMY.TXT", "SOLFSMY.TXT", "DTCFILE.TXT"]
    # 23:30 straddles midnight: 73 K and 60 K round to 67 K.
    assert {k: v.item() for k, v in result.values.items()} == {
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
    trace = next(t for t in result.provenance if t.parameter == "dTc")
    assert trace.sources[0].interpolation_status == "model_linear"
    assert set(trace.sources[0].source_time_tags) == {
        window.start,
        window.start + timedelta(hours=1),
    }
    assert provider.resolve(req, meta).values["dTc"] == 67 and len(calls) == 3
    saved = provider.manifest.read_bytes()
    entries = json.loads(saved)
    # A bad hash must never authorize reading altered data.
    raw = tmp_path / entries[-1]["path"]
    raw.write_bytes(b"corrupted fixture")
    failures.extend([503, 503])
    with pytest.raises(DriverError, match="503"):
        provider.resolve(req, meta)
    assert provider.manifest.read_bytes() == saved
    assert len(calls) == 5


@pytest.mark.parametrize("kind", ["foreign", "stale", "missing", "duplicate", "range"])
def test_set_invalid_snapshot_fails_closed(synthetic_set, kind, monkeypatch):
    import json
    import os
    from dataclasses import replace

    provider, req, meta, calls, failures, files = synthetic_set
    if kind == "missing":
        files.update(responses(last_day=False))
        with pytest.raises(DriverError, match="Missing SET dTc"):
            provider.resolve(req, meta)
        assert not provider.manifest.exists()
        return
    if kind in ("duplicate", "range"):
        parse = provider.source.parse

        def corrupted(product, *args):
            rows = list(parse(product, *args))
            if product.product_id == "DTCFILE.TXT":
                row = next(r for r in rows if r.time_utc.hour == 23 and r.time_utc.day == 1)
                if kind == "duplicate":
                    rows.append(row)
                else:
                    rows[rows.index(row)] = replace(row, value=2001.0)
            return rows

        monkeypatch.setattr(provider.source, "parse", corrupted)
        with pytest.raises(DriverError, match="Duplicate SET|Invalid SET"):
            provider.resolve(req, meta)
        assert not provider.manifest.exists()
        return
    provider.resolve(req, meta)
    if kind == "foreign":
        entries = json.loads(provider.manifest.read_text())
        entries[0]["path"] = "../unrelated"
        provider.manifest.write_text(json.dumps(entries))
    else:
        os.utime(provider.manifest, (1, 1))
    failures.append(404)
    with pytest.raises(DriverError, match="404"):
        provider.resolve(req, meta)
    assert len(calls) == 3
