import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from threading import Event

import duckdb
import httpx
import pytest

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.core.operation import operation_context
from thermodensity.data.coverage import CoverageState
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService, SyncMode, SyncPolicy
from thermodensity.data.types import Quality, TimeWindow, parse_utc

T0 = datetime(2024, 1, 1, tzinfo=UTC)
STEP = timedelta(hours=3)


def test_offline_disjoint_gap_fill_and_duplicate_download(tmp_path: Path) -> None:
    repo = ObservationRepository(tmp_path / "test.duckdb")
    provider = GfzProvider()
    product = provider.products[1]
    calls = []
    allowed = {1, 3}
    now = T0 + timedelta(days=60)

    def responder(request: httpx.Request) -> httpx.Response:
        start = parse_utc(request.url.params["start"])
        end = parse_utc(request.url.params["end"])
        calls.append((start, end))
        times = [T0 + i * STEP for i in sorted(allowed) if start <= T0 + i * STEP <= end]
        payload = {
            "datetime": [t.isoformat() for t in times],
            "ap": [0] * len(times),
            "status": ["def"] * len(times),
        }
        return httpx.Response(200, json=payload)

    window = TimeWindow(T0, T0 + 5 * STEP)
    expected = tuple(TimeWindow(T0 + i * STEP, T0 + (i + 1) * STEP) for i in (0, 2, 4))
    with httpx.Client(transport=httpx.MockTransport(responder)) as client:
        service = DataSynchronizationService(
            repo,
            tmp_path,
            client,
            (provider,),
            policy=SyncPolicy(min_request_interval=0),
            now=lambda: now,
        )
        assert service.synchronize(product, window).after.missing["ap"] == (window,)
        assert calls == []
        seed = service.manual_update("gfz", product.product_id, window)
        assert len(seed.jobs) == 1 and seed.after.missing["ap"] == expected
        allowed.update({0, 2, 4})
        calls.clear()
        filled = service.synchronize(product, window, mode=SyncMode.ONLINE)
        assert filled.after.complete and len(filled.jobs) == 3
        assert calls == [(gap.start, gap.end - timedelta(seconds=1)) for gap in expected]
        assert not service.synchronize(product, window, mode=SyncMode.ONLINE).jobs
        service.manual_update("gfz", product.product_id, window)

    rows = repo.query(window, revisions=True)
    assert len(rows) == 5
    for row in rows.itertuples():
        assert sha256((tmp_path / str(row.raw_path)).read_bytes()).hexdigest() == row.sha256
    with duckdb.connect(str(repo.database_path)) as connection:
        sql = "SELECT state, count(*) FROM thermodensity.dataset_coverage GROUP BY state"
        assert dict(connection.execute(sql).fetchall()).keys() == {"missing", "available"}


def test_retry_and_permanent_failure_keep_good_data_and_expose_remaining_gap(
    tmp_path: Path,
) -> None:
    provider = GfzProvider()
    product = provider.products[0]
    repo = ObservationRepository(tmp_path / "retry.duckdb")
    retries = []
    requested = 0

    def responder(request: httpx.Request) -> httpx.Response:
        nonlocal requested
        requested += 1
        if requested == 1:
            raise httpx.ReadTimeout("unresponsive", request=request)
        if requested == 2:
            return httpx.Response(503)
        if requested == 3:
            return httpx.Response(
                200,
                json={
                    "datetime": [T0.isoformat(), (T0 + STEP).isoformat()],
                    "Kp": [1, -1],
                    "status": ["def", "pre"],
                },
            )
        return httpx.Response(400)

    with httpx.Client(transport=httpx.MockTransport(responder)) as client:
        service = DataSynchronizationService(
            repo,
            tmp_path,
            client,
            (provider,),
            policy=SyncPolicy(min_request_interval=0, retry_backoff=0.25),
            sleep=retries.append,
            now=lambda: T0 + timedelta(days=10),
        )
        window = TimeWindow(T0, T0 + 2 * STEP)
        first = service.synchronize(product, window, mode=SyncMode.ONLINE)
        assert first.jobs[0].attempts == 3 and first.jobs[0].error is None
        assert retries == [0.25, 0.5]
        gap = TimeWindow(T0 + STEP, T0 + 2 * STEP)
        assert first.after.missing["Kp"] == (gap,)
        next_ = service.synchronize(product, window, mode=SyncMode.ONLINE)
        assert next_.jobs[0].attempts == 1 and "HTTP 400" in (next_.jobs[0].error or "")
        assert next_.after.missing["Kp"] == (gap,)

    rows = repo.query(window)
    assert rows.quality_flag.tolist() == [Quality.VALID, Quality.FILL_VALUE]
    assert rows.iloc[0].value == 1


def test_recent_provisional_refresh_then_definitive_is_excluded(tmp_path: Path) -> None:
    provider = GfzProvider()
    product = provider.products[2]
    repo = ObservationRepository(tmp_path / "recent.duckdb")
    stamp = T0 + timedelta(hours=3)
    current = "pre"
    day = timedelta(days=1)
    window = TimeWindow(T0, T0 + day)

    def responder(request: httpx.Request) -> httpx.Response:
        body = {
            "datetime": [T0.isoformat()],
            "Ap": [5 if current == "pre" else 8],
            "status": [current],
        }
        return httpx.Response(200, content=json.dumps(body).encode())

    with httpx.Client(transport=httpx.MockTransport(responder)) as client:
        service = DataSynchronizationService(
            repo,
            tmp_path,
            client,
            (provider,),
            policy=SyncPolicy(refresh_after=day, min_request_interval=0),
            now=lambda: stamp,
        )
        initial = service.synchronize(product, window, mode=SyncMode.ONLINE)
        assert initial.after.complete and initial.after.spans[0].state == CoverageState.AVAILABLE
        assert not service.synchronize(product, window, mode=SyncMode.ONLINE).jobs
        stamp += day * 2
        current = "def"
        renewed = service.synchronize(product, window, mode=SyncMode.ONLINE)
        assert renewed.before.stale["Ap"] == (window,)
        assert len(renewed.jobs) == 1 and renewed.after.complete and not renewed.after.stale["Ap"]
        stamp += day * 2
        assert not service.synchronize(product, window, mode=SyncMode.ONLINE).jobs

    assert repo.query(window).value.tolist() == [8]
    assert repo.query(window, revisions=True).processing_level.tolist() == [
        "provisional",
        "definitive",
    ]


def test_validation_error_is_archived_without_retries(tmp_path: Path) -> None:
    provider = GfzProvider()
    product = provider.products[2]
    repo = ObservationRepository(tmp_path / "invalid.duckdb")
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, content=b"<html>upstream error</html>")
        )
    ) as client:
        service = DataSynchronizationService(repo, tmp_path, client, (provider,))
        result = service.synchronize(
            product, TimeWindow(T0, T0 + timedelta(days=1)), mode=SyncMode.ONLINE
        )
    assert len(result.jobs) == 1 and result.jobs[0].attempts == 1
    assert "Invalid JSON" in (result.jobs[0].error or "")
    assert not result.after.complete
    assert len(list(tmp_path.glob("raw/gfz/Ap/*.raw"))) == 1


def test_response_size_limit_rejects_payload_before_archiving(tmp_path: Path) -> None:
    provider = GfzProvider()
    product = provider.products[2]
    repo = ObservationRepository(tmp_path / "oversize.duckdb")
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, content=b"12345"))
    ) as client:
        service = DataSynchronizationService(
            repo, tmp_path, client, (provider,), policy=SyncPolicy(max_response_bytes=4)
        )
        result = service.synchronize(
            product, TimeWindow(T0, T0 + timedelta(days=1)), mode=SyncMode.ONLINE
        )
    assert result.jobs[0].attempts == 1
    assert "exceeds 4 bytes" in (result.jobs[0].error or "")
    assert not (tmp_path / "raw").exists()


@pytest.mark.parametrize("moment", ["before", "response", "backoff", "network"])
def test_terminal_state_survives_restart(tmp_path: Path, moment: str) -> None:
    path = tmp_path / "status.duckdb"
    repo = ObservationRepository(path)
    provider = GfzProvider()
    product = provider.products[0]
    window = TimeWindow(T0, T0 + STEP)
    stop = Event()
    requests = 0

    def responder(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        if moment == "response":
            stop.set()
            return httpx.Response(200, json={"datetime": [T0.isoformat()], "Kp": [5]})
        raise httpx.ConnectError("fixture network failure", request=request)

    def progress(message: object) -> None:
        if moment == "backoff" and "退避" in str(message):
            stop.set()

    if moment == "before":
        stop.set()
    policy = SyncPolicy(max_attempts=2, min_request_interval=0, retry_backoff=0)
    with httpx.Client(transport=httpx.MockTransport(responder)) as client:
        service = DataSynchronizationService(repo, tmp_path, client, (provider,), policy=policy)
        with operation_context(progress, stop):
            if moment == "network":
                result = service.synchronize(product, window, mode=SyncMode.ONLINE)
                assert result.jobs[0].attempts == 2
            else:
                with pytest.raises(SimulationCancelled):
                    service.synchronize(product, window, mode=SyncMode.ONLINE)

    repo = ObservationRepository(path)
    if moment == "before":
        assert requests == 0
        assert repo.download_jobs().empty
    else:
        expected = "failed" if moment == "network" else "cancelled"
        assert repo.download_jobs().status.tolist() == [expected]
        assert len(repo.download_jobs(status=expected)) == 1
        assert repo.download_jobs(status="success").empty
        if moment == "response":
            raw = repo.download_jobs().iloc[0]
            assert sha256((tmp_path / raw.relative_path).read_bytes()).hexdigest() == raw.sha256
    assert repo.query(window).empty


def test_throttled_and_truncated_http_response_are_retried(tmp_path: Path) -> None:
    repo = ObservationRepository(tmp_path / "network.duckdb")
    provider = GfzProvider()
    product = provider.products[0]
    calls = 0
    waits = []
    content = json.dumps({"datetime": [T0.isoformat()], "Kp": [2], "status": ["def"]}).encode()

    def responder(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "3"})
        if calls == 2:
            return httpx.Response(
                200, headers={"Content-Length": str(len(content) + 24)}, content=content
            )
        return httpx.Response(200, content=content)

    with httpx.Client(transport=httpx.MockTransport(responder)) as client:
        service = DataSynchronizationService(
            repo,
            tmp_path,
            client,
            (provider,),
            sleep=waits.append,
            policy=SyncPolicy(retry_backoff=0.5, min_request_interval=0),
        )
        window = TimeWindow(T0, T0 + STEP)
        result = service.synchronize(product, window, mode=SyncMode.ONLINE)
        assert result.after.complete and result.jobs[0].attempts == 3
        assert not service.synchronize(product, window, mode=SyncMode.ONLINE).jobs
    assert calls == 3 and waits == [3, 1]
    assert len(repo.query(window, revisions=True)) == 1
    assert len(repo.download_jobs()) == 1


def test_cancel_after_second_chunk_response_retains_first_commit(tmp_path: Path) -> None:
    from dataclasses import replace

    from thermodensity.data.types import Product

    class SingleSampleGfz(GfzProvider):
        @property
        def products(self) -> tuple[Product, ...]:
            return (replace(super().products[0], max_request=STEP),)

    repo = ObservationRepository(tmp_path / "chunks.duckdb")
    provider = SingleSampleGfz()
    product = provider.products[0]
    window = TimeWindow(T0, T0 + 2 * STEP)
    stop = Event()
    calls = 0

    def responder(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 2:
            stop.set()
        return httpx.Response(
            200, json={"datetime": [request.url.params["start"]], "Kp": [3], "status": ["def"]}
        )

    with httpx.Client(transport=httpx.MockTransport(responder)) as client:
        service = DataSynchronizationService(
            repo, tmp_path, client, (provider,), policy=SyncPolicy(min_request_interval=0)
        )
        with operation_context(None, stop), pytest.raises(SimulationCancelled):
            service.synchronize(product, window, mode=SyncMode.ONLINE)
        reopened = ObservationRepository(repo.database_path)
        assert reopened.query(window).value.tolist() == [3]
        assert reopened.download_jobs().status.tolist() == ["cancelled", "success"]
        assert len(list(tmp_path.glob("raw/gfz/Kp/*.raw"))) == 2
        retry = service.synchronize(product, window, mode=SyncMode.ONLINE)
        assert retry.after.complete and retry.jobs[0].window.start == T0 + STEP
    assert len(reopened.query(window, revisions=True)) == 2
