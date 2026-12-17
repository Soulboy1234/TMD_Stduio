"""Offline desktop batches with synthetic NASA and GFZ responses."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import DownloadError
from thermodensity.data.synchronization import SyncMode
from thermodensity.data.types import TimeWindow
from thermodensity.services.desktop_data import DesktopDataService

START = datetime(2024, 2, 29, 12, tzinfo=UTC)
CDA = "cdaweb.gsfc.nasa.gov"
WEB = "omniweb.gsfc.nasa.gov"
GFZ = "kp.gfz.de"
CLOUD = "gov-nasa-hdrl-data1.s3.amazonaws.com"
SPDF = "spdf.gsfc.nasa.gov"


def desktop(tmp_path, monkeypatch, handler, **options):
    original = httpx.Client
    monkeypatch.setattr(
        "thermodensity.services.desktop_data.httpx.Client",
        lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs),
    )
    return DesktopDataService(
        AppSettings(
            data_root=tmp_path,
            sync_min_request_interval_seconds=0,
            sync_retry_backoff_seconds=0,
            **options,
        )
    )


@pytest.mark.parametrize("archives", [False, True])
def test_unreachable_origins_share_retries_only_within_batch(tmp_path, monkeypatch, archives):
    calls = []
    online = False

    def handler(request):
        host = request.url.host
        calls.append(host)
        if host == GFZ:
            return httpx.Response(
                200, json={"datetime": [START.isoformat()], "Kp": [2], "status": ["def"]}
            )
        if not online:
            raise httpx.ConnectTimeout("synthetic handshake timeout", request=request)
        assert host == CDA
        if request.url.path.endswith("/info"):
            return httpx.Response(
                200,
                json={
                    "status": {"code": 1200},
                    "startDate": START.isoformat(),
                    "stopDate": START.isoformat(),
                    "parameters": [
                        {"name": "Time", "type": "isotime"},
                        {"name": "SYM_H", "type": "integer", "units": "nT", "fill": "99999"},
                    ],
                },
            )
        return httpx.Response(200, text="2024-02-29T12:00:00Z,-6\n")

    def ftps(timeout, limit):
        calls.append(SPDF)
        raise DownloadError(f"{SPDF} fixture", retryable=True, endpoint_unavailable=True)

    monkeypatch.setattr("thermodensity.data.providers.omni.download_daily_archive", ftps)
    service = desktop(tmp_path, monkeypatch, handler, sync_archive_fallback=archives)
    start = START.replace(hour=0)
    outcomes = service.sync_products(
        service.products[:5], TimeWindow(start, start + timedelta(days=1)), SyncMode.ONLINE, set()
    )
    extra = [CLOUD] * 3 + [SPDF] * 3 if archives else []
    assert calls == [CDA, WEB] * 3 + extra + [GFZ]
    failed = [item.result.jobs[0] for item in outcomes[:4]]
    assert all(job.error and job.endpoint_unavailable for job in failed)
    expected = [3, 3, 0, 3] if archives else [3, 0, 0, 0]
    assert [job.attempts for job in failed] == expected
    if archives:
        assert CLOUD in failed[1].error and SPDF in failed[3].error
        assert CLOUD in failed[2].error and "本轮" in failed[2].error
    else:
        assert all(WEB in job.error and "本轮" in job.error for job in failed[1:])
    assert sorted(service.jobs().attempts.tolist()) == sorted([*expected, 1])
    assert outcomes[4].result.jobs[0].rows == 1
    assert not any(item.result.after.complete for item in outcomes[:4])

    online = True
    calls.clear()
    product = service.products[1]
    window = TimeWindow(START, START + timedelta(minutes=1))
    recovered = service.sync(product, window, SyncMode.ONLINE, set())
    assert calls == [CDA, CDA] and recovered.jobs[0].rows == 1
    assert set(service.repository.query(window).value) == {2, -6}


def test_hourly_outage_still_allows_minute_fallback_and_new_batch_rechecks_primary(
    tmp_path, monkeypatch
):
    calls = []
    fixture = (
        Path(__file__).parents[1] / "fixtures/space_weather/omni_high_res_synthetic.html"
    ).read_bytes()

    def handler(request):
        calls.append(request.url.host)
        if request.url.host == CDA:
            raise httpx.ConnectError("synthetic offline", request=request)
        if request.url.params["res"] == "hour":
            # OMNIWeb can connect while rejecting just this product.
            return httpx.Response(503)
        return httpx.Response(200, content=fixture)

    service = desktop(tmp_path, monkeypatch, handler, sync_max_attempts=2)
    window = TimeWindow(START, START + timedelta(minutes=1))
    first, second = service.sync_products(service.products[:2], window, SyncMode.ONLINE, set())
    assert "HTTP 503" in first.result.jobs[0].error
    assert second.result.after.complete and second.result.jobs[0].rows == 15
    assert calls == [CDA, WEB, CDA, WEB, WEB]
    calls.clear()
    service.sync_products([second.product], window, SyncMode.MANUAL, set())
    assert calls == [CDA, WEB]


@pytest.mark.parametrize("error", ["http", "read", "transient"])
def test_product_failures_do_not_block_other_products(tmp_path, monkeypatch, error):
    calls = []

    def handler(request):
        name = request.url.params["index"]
        calls.append(name)
        if name == "Kp":
            if error == "read":
                raise httpx.ReadTimeout("synthetic", request=request)
            if error == "transient" and len(calls) == 1:
                raise httpx.ConnectTimeout("synthetic", request=request)
            return httpx.Response(503)
        return httpx.Response(
            200, json={"datetime": [START.isoformat()], "ap": [7], "status": ["def"]}
        )

    service = desktop(tmp_path, monkeypatch, handler, sync_max_attempts=2)
    first, second = service.sync_products(
        service.products[4:6], TimeWindow(START, START + timedelta(hours=3)), SyncMode.ONLINE, set()
    )
    assert calls == ["Kp", "Kp", "ap"]
    assert first.result.jobs[0].error and second.result.after.complete


@pytest.mark.parametrize(("timeout", "connect"), [(25, 6), (2, 2)])
def test_connection_timeout_preserves_read_timeout_and_shorter_user_limits(
    tmp_path, monkeypatch, timeout, connect
):
    def handler(request):
        limits = request.extensions["timeout"]
        assert limits["connect"] == connect and limits["read"] == timeout
        return httpx.Response(
            200, json={"datetime": [START.isoformat()], "Kp": [2], "status": ["def"]}
        )

    service = desktop(tmp_path, monkeypatch, handler, sync_timeout_seconds=timeout)
    result = service.sync(
        service.products[4], TimeWindow(START, START + timedelta(hours=3)), SyncMode.ONLINE, set()
    )
    assert result.after.complete
