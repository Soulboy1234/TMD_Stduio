"""Synthetic HTTP payloads and disposable DuckDB databases. No live downloads."""

import json
import math
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Event
from unittest.mock import Mock

import httpx
import pytest

from thermodensity.core.exceptions import (
    DataFormatError,
    DownloadError,
    SimulationCancelled,
    StorageError,
)
from thermodensity.core.operation import operation_context
from thermodensity.data.database.backup import schema_version
from thermodensity.data.database.schema import connect, initialize_database
from thermodensity.data.ingestion.archive import store_raw
from thermodensity.data.providers.base import Payload, _retry_after, download_http, json_object
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.data.providers.hapi import HapiProvider, _version_level
from thermodensity.data.providers.jb2008_drivers import JB2008DriverProvider
from thermodensity.data.providers.omni import OmniProvider, decode_omni_kp
from thermodensity.data.providers.omni_high_res import download_high_res
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService, SyncMode, SyncPolicy
from thermodensity.data.types import TimeWindow

T = datetime(2024, 1, 1, tzinfo=UTC)
SPAN = TimeWindow(T, T + timedelta(hours=3))
URL = "https://example.invalid/offline"
GFZ = GfzProvider()
KP = GFZ.products[0]
TIME = {"name": "Time", "type": "isotime"}
BX = {"name": "BX_GSE1800", "type": "double", "fill": "999.9", "units": "nT"}
INFO = {
    "status": {"code": 1200},
    "startDate": T.isoformat(),
    "stopDate": SPAN.end.isoformat(),
    "parameters": [TIME, BX],
}


def payload(value, role="data"):
    return Payload(role, URL, value if isinstance(value, bytes) else json.dumps(value).encode(), {})


@pytest.mark.parametrize(
    "change,error",
    [
        ({"status": {"code": 1500}}, "info"),
        ({"parameters": [TIME, TIME]}, "info"),
        ({"parameters": [BX, TIME]}, "info"),
        ({"parameters": [TIME]}, "recognized"),
        ({"parameters": [TIME, BX | {"units": "K"}]}, "units"),
        ({"parameters": [TIME, BX | {"fill": "missing"}]}, "fill"),
        ({"startDate": "unknown"}, "availability"),
    ],
)
def test_invalid_hapi_metadata(change, error):
    provider = OmniProvider()
    fetch = Mock(return_value=payload(INFO | change, "info"))
    with pytest.raises(DataFormatError, match=error):
        provider.download(provider.products[0], SPAN, fetch)
    fetch.assert_called_once()


def test_hapi_no_data_distinct_from_invalid_data():
    omni = OmniProvider()
    product = omni.products[0]
    provider = HapiProvider(URL, (replace(omni._specs[product], version_column="Version"),))
    info = payload(INFO, "info")
    invalid = payload(
        INFO | {"parameters": [TIME, BX, {"name": "Version", "type": "double"}]}, "info"
    )
    with pytest.raises(DataFormatError, match="info"):
        provider.parse(product, SPAN, (invalid,))
    later = TimeWindow(T + timedelta(days=1), T + timedelta(days=2))
    replies = provider.download(product, later, Mock(return_value=info))
    assert replies == (info,) and provider.parse(product, later, replies) == ()
    assert provider.parse(product, SPAN, (info, payload({"status": {"code": 1201}}))) == ()
    for body in (b'{"status":{"code":1500}}', b"\n2024-01-01T00:30:00Z,1,2\n"):
        with pytest.raises(DataFormatError):
            provider.parse(product, SPAN, (info, payload(body)))
    with pytest.raises(DataFormatError, match="version"):
        _version_level("-1")
    with pytest.raises(DataFormatError, match="JSON object"):
        json_object(payload([]))
    with pytest.raises(ValueError, match="1/5-minute"):
        download_high_res(product, SPAN, Mock(), URL)


@pytest.mark.parametrize(
    "time,status",
    [
        (T.isoformat(), ["def", "pre"]),
        (1, ["def"]),
        (T.isoformat(), [1]),
        ("2024-01-01T02:00:00Z", ["def"]),
        (SPAN.end.isoformat(), ["def"]),
    ],
)
def test_gfz_requires_native_cadence_status_and_half_open_window(time, status):
    with pytest.raises(DataFormatError, match="GFZ"):
        GFZ.parse(KP, SPAN, (payload({"datetime": [time], "Kp": [3], "status": status}),))


@pytest.mark.parametrize(
    "n,data",
    [
        (0, b"# only comments"),
        (1, b"\xff"),
        (0, b"2024 1"),
        (0, b"2024 1 2460311.0 " + b"100 " * 8 + b"XXXX"),
        (1, b"DTC 2024 367 " + b"1 " * 24),
        (1, b"DTC 2024 1 " + b"2.5 " * 24),
        (1, b"DTC 2024 1"),
    ],
)
def test_set_rejects_malformed_dates_columns_flags_and_units(n, data):
    source = JB2008DriverProvider()
    with pytest.raises(DataFormatError, match="SET"):
        source.parse(source.products[n], SPAN, (payload(data),))


def test_protocol_errors_and_expired_retry():
    assert _retry_after("Mon, 01 Jan 2024 00:00:00 GMT") == 0
    assert _retry_after("Mon, 01 Jan 2024 00:00:00") is None
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(206))) as client:
        with pytest.raises(DownloadError, match="partial"):
            download_http(client, URL, {}, "data", 256)
        with pytest.raises(DownloadError, match="HTTPError"):
            download_http(
                Mock(stream=Mock(side_effect=httpx.HTTPError("bad"))), URL, {}, "data", 256
            )
    source = JB2008DriverProvider()
    with pytest.raises(DataFormatError, match="Unsupported"):
        source.download(KP, SPAN, Mock())
    with pytest.raises(DataFormatError, match="Unsupported"):
        source.parse(KP, SPAN, ())
    assert all(math.isnan(decode_omni_kp(v)) for v in [-1, 25, 3.3, 91])


def test_invalid_configuration_and_registry(tmp_path):
    with pytest.raises(ValueError, match="start"):
        TimeWindow(T, T)
    with pytest.raises(ValueError, match="Cadence"):
        SPAN.aligned(0)
    with pytest.raises(ValueError, match="product"):
        replace(KP, parameters=("Kp", "Kp"))
    with pytest.raises(ValueError, match="policy"):
        SyncPolicy(max_attempts=0)
    repo = ObservationRepository(tmp_path / "obs.duckdb")
    with pytest.raises(ValueError, match="Duplicate"):
        DataSynchronizationService(repo, tmp_path, Mock(), (GFZ, GFZ))
    service = DataSynchronizationService(repo, tmp_path, Mock(), (GFZ,))
    assert service.products == GFZ.products
    with pytest.raises(ValueError, match="Unregistered"):
        service.product(KP.source, "bad")
    with pytest.raises(ValueError, match="Invalid parameters"):
        service.check_coverage(KP, SPAN, ["Ap"])
    with pytest.raises(ValueError, match="mismatch"):
        service.synchronize(replace(KP, max_request=KP.step), SPAN, mode=SyncMode.MANUAL)
    gap = TimeWindow(T + timedelta(minutes=1), T + timedelta(minutes=2))
    assert service.check_coverage(KP, gap).complete
    assert not service.coverage.history(KP).empty


def test_migration_holes_rejected_by_backup_and_open(tmp_path):
    db = tmp_path / "db.duckdb"
    initialize_database(db)
    with connect(db) as con:
        con.execute("DELETE FROM schema_migrations WHERE version=1")
        with pytest.raises(StorageError, match="migration"):
            schema_version(con)
    with pytest.raises(StorageError, match="migration"):
        initialize_database(db)
    with pytest.raises(StorageError, match="directory"):
        initialize_database(db / "nested.duckdb")


def test_immutable_raw_snapshot_and_atomic_job_failure(tmp_path):
    data = payload({"datetime": [T.isoformat()], "Kp": [3], "status": ["def"]})

    def store(root):
        return store_raw(root, KP, "data", URL, data.body, {}, T)

    (row,) = GFZ.parse(KP, SPAN, (data,))
    raw = store(tmp_path)
    repo = ObservationRepository(tmp_path / "db.duckdb")
    job = repo.start_job(KP, SPAN, T)
    for product, rows, files, reason in [
        (KP, [row], [], "snapshot"),
        (GFZ.products[1], [row], [raw], "match"),
        (KP, [replace(row, time_utc=SPAN.end)], [raw], "outside"),
    ]:
        with pytest.raises(StorageError, match=reason):
            repo.complete_job(job, product, SPAN, rows, files, T, 1)
        assert repo.query(SPAN).empty
    repo.complete_job(job, KP, SPAN, [row], [raw], T, 1)
    with pytest.raises(StorageError, match="no longer running"):
        repo.complete_job(job, KP, SPAN, [row], [raw], T, 1)
    assert repo.query(SPAN).value.tolist() == [3]
    path = tmp_path / raw.relative_path
    path.write_bytes(b"changed fixture")
    with pytest.raises(StorageError, match="SHA-256"):
        store(tmp_path)
    assert path.read_bytes() == b"changed fixture"
    with pytest.raises(StorageError, match="archive"):
        store(path)


def test_cancel_wins_over_concurrent_transport_failure(tmp_path):
    stop = Event()

    def transport(request):
        stop.set()
        raise httpx.ConnectError("synthetic", request=request)

    repo = ObservationRepository(tmp_path / "db.duckdb")
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        service = DataSynchronizationService(repo, tmp_path, client, (GFZ,))
        with operation_context(None, stop), pytest.raises(SimulationCancelled):
            service.synchronize(KP, SPAN, mode=SyncMode.MANUAL)
    assert repo.download_jobs().status.tolist() == ["cancelled"]
    assert repo.query(SPAN).empty


def test_batch_sync_isolates_errors_but_stops_on_cancellation(tmp_path, monkeypatch):
    from thermodensity.core.config import AppSettings
    from thermodensity.services import desktop_data

    service = desktop_data.DesktopDataService(AppSettings(data_root=tmp_path))
    first, second = service.products[:2]
    blocked = {first.source}
    with pytest.raises(ValueError, match="已停用"):
        service.sync(first, SPAN, SyncMode.ONLINE, blocked)
    with pytest.raises(ValueError, match="均已停用"):
        service.sync_products([first], SPAN, SyncMode.ONLINE, blocked)
    with pytest.raises(ValueError, match="没有"):
        service.sync_products([], SPAN, SyncMode.OFFLINE, set())

    backend = Mock()
    monkeypatch.setattr(desktop_data, "DataSynchronizationService", Mock(return_value=backend))
    result = object()
    backend.synchronize.side_effect = [OSError("fixture"), result]
    left, right = service.sync_products([first, second], SPAN, SyncMode.OFFLINE, blocked)
    assert left.error == "fixture" and left.result is None
    assert right.product == second and right.result is result
    backend.synchronize.reset_mock()
    backend.synchronize.side_effect = SimulationCancelled("cancel")
    with pytest.raises(SimulationCancelled):
        service.sync_products([first, second], SPAN, SyncMode.OFFLINE, set())
    backend.synchronize.assert_called_once()


def test_observation_summaries_preserve_gaps_and_normalize_utc():
    import pandas as pd

    from thermodensity.services import desktop_data as desktop

    series = desktop.Series("synthetic", "nT", "fixture", (), ())
    assert desktop.nearest_observation(series, T) is None
    assert desktop.nearest_observation(replace(series, times=(T,), values=(math.nan,)), T) is None
    assert desktop._density_level(0, 24) == desktop._density_level(1, 0) == 0
    assert desktop._iso(None) is desktop._iso(pd.NaT) is None
    assert desktop._iso(T.replace(tzinfo=None)) == desktop._iso("2024-01-01T08:00:00+08:00")
    for left, right in [(T, SPAN.end), (SPAN.end, T)]:
        assert desktop._earliest(left, right) == T and desktop._latest(left, right) == SPAN.end


def test_bad_observation_filters_rejected_before_query():
    from thermodensity.services.data_service import DataService

    repository = Mock()
    service = DataService(repository)
    with pytest.raises(ValueError, match="Unknown parameters"):
        service.query_dataframe(SPAN, parameters=["unknown"])
    with pytest.raises(ValueError, match="positive"):
        service.query_dataframe(SPAN, cadence_seconds=0)
    repository.query.assert_not_called()


def test_model_setup_closes_logging_on_database_error(tmp_path, monkeypatch):
    from thermodensity.core.config import AppSettings
    from thermodensity.services import model_service

    scope = Mock()
    monkeypatch.setattr(model_service, "configure_logging", Mock(return_value=scope))
    monkeypatch.setattr(
        model_service, "ObservationRepository", Mock(side_effect=StorageError("fixture"))
    )
    with pytest.raises(StorageError, match="fixture"):
        model_service.ModelService.from_settings(AppSettings(data_root=tmp_path))
    scope.close.assert_called_once()


def test_build_revision_provenance_is_optional(tmp_path, monkeypatch):
    from thermodensity.services import model_service

    package = tmp_path / "src/thermodensity"
    package.mkdir(parents=True)
    monkeypatch.setattr(model_service, "__file__", str(package / "services/model_service.py"))
    assert model_service._git_commit() is None
    (package / "_build_revision.txt").write_text("a" * 40 + "\n")
    assert model_service._git_commit() == "a" * 40
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(
        model_service.subprocess, "check_output", Mock(side_effect=OSError("git missing"))
    )
    assert model_service._git_commit() is None


def test_repositories_never_resurrect_purged_or_missing_outputs(tmp_path):
    from uuid import uuid4

    from thermodensity.data.repositories.model_runs import ModelRunRepository
    from thermodensity.data.repositories.orbit_runs import OrbitRunRepository

    database = tmp_path / "synthetic.duckdb"
    initialize_database(database)
    run_id = str(uuid4())
    orbit = OrbitRunRepository(database)
    with pytest.raises(ValueError, match="pagination"):
        orbit.list_runs(offset=-1)
    with pytest.raises(ValueError, match="未保存"):
        ModelRunRepository(database).sample_output(run_id)
    with connect(database) as connection:
        connection.execute(
            "INSERT INTO result_purges (kind,run_id,purged_at) VALUES ('orbit',?,?)", [run_id, T]
        )
    orbit.record({"run_id": run_id})
    assert orbit.is_purged(run_id) and orbit.list_runs() == []
