"""Mocked transport failures stop pending gaps without losing stored observations."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from thermodensity.data.ingestion.archive import store_raw
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService, SyncMode, SyncPolicy
from thermodensity.data.types import Observation, ProcessingLevel, Quality, TimeWindow
from thermodensity.models.drivers.database import DatabaseDriverReader
from thermodensity.services.data_service import DataService

T = datetime(2024, 1, 1, tzinfo=UTC)
STEP = timedelta(hours=3)


def test_connect_failure_retries_one_gap_then_stops_and_later_call_can_recover(tmp_path):
    p = GfzProvider()
    product = p.products[0]
    repo = ObservationRepository(tmp_path / "db.duckdb")
    window = TimeWindow(T, T + 5 * STEP)
    job = repo.start_job(product, window, T)
    rows = [
        Observation(
            T + i * STEP,
            "Kp",
            2,
            "2",
            "index",
            "synthetic",
            Quality.VALID,
            ProcessingLevel.DEFINITIVE,
        )
        for i in (1, 3)
    ]
    raw = store_raw(
        tmp_path, product, "data", "https://example.invalid/fixture", b"synthetic", {}, T
    )
    repo.complete_job(job, product, window, rows, (raw,), T, 1)
    calls = []
    online = [False]

    def handler(request):
        calls.append(request)
        if not online[0]:
            raise httpx.ConnectTimeout("synthetic TLS failure", request=request)
        start = datetime.fromisoformat(request.url.params["start"])
        return httpx.Response(
            200, json={"datetime": [start.isoformat()], "Kp": [3], "status": ["def"]}
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        s = DataSynchronizationService(
            repo,
            tmp_path,
            c,
            (p,),
            policy=SyncPolicy(min_request_interval=0, retry_backoff=0),
            now=lambda: T + timedelta(days=60),
            sleep=lambda _: None,
        )
        result = s.synchronize(product, window, mode=SyncMode.ONLINE)
        assert len(calls) == 3 and len(result.jobs) == 1
        assert result.jobs[0].endpoint_unavailable is True
        assert result.jobs[0].attempts == 3 and len(result.after.missing["Kp"]) == 3
        assert repo.query(window).value.tolist() == [2, 2]
        assert repo.download_jobs().iloc[0].status == "failed"
        online[0] = True
        calls.clear()
        recovered = s.synchronize(product, window, mode=SyncMode.ONLINE)
        assert recovered.after.complete and len(calls) == 3
        assert len(repo.query(window, revisions=True)) == 5


@pytest.mark.parametrize("retain_invalid", [False, True])
def test_reader_stops_later_disjoint_windows_and_marks_unvisited_stale(tmp_path, retain_invalid):
    from contextlib import contextmanager

    provider = GfzProvider()
    product = provider.products[2]
    repo = ObservationRepository(tmp_path / "db.duckdb")
    tags = [T, T + timedelta(days=2)]
    for tag in tags:
        w = TimeWindow(tag, tag + timedelta(days=1))
        job = repo.start_job(product, w, T)
        raw = store_raw(
            tmp_path, product, "data", "https://example.invalid/fixture", b"synthetic", {}, T
        )
        row = Observation(
            tag, "Ap", 7, "7", "index", "synthetic", Quality.VALID, ProcessingLevel.PROVISIONAL
        )
        repo.complete_job(job, product, w, (row,), (raw,), T, 1)
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx.ConnectTimeout("fixture offline", request=request)

    @contextmanager
    def sync():
        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            yield DataSynchronizationService(
                repo,
                tmp_path,
                c,
                (provider,),
                policy=SyncPolicy(min_request_interval=0, max_attempts=2, retry_backoff=0),
                now=lambda: T + timedelta(days=5),
                sleep=lambda _: None,
            )

    reader = DatabaseDriverReader(DataService(repo), sync)
    result = reader.read(
        product, "Ap", tags, "index", synchronize=True, retain_invalid=retain_invalid
    )
    assert len(calls) == 2
    assert result.values == dict.fromkeys(tags, 7)
    assert all("stale" in source.quality_flags for source in result.sources)
    assert all(source.affected_time_windows for source in result.sources)
    assert {t for source in result.sources for t in source.source_time_tags} == set(tags)
