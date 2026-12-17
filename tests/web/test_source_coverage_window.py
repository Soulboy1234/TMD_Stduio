"""Synthetic GFZ time tags for source-level, half-open download windows."""

import httpx
import pytest
from conftest import mock_http, wait_job


@pytest.mark.parametrize(
    ("samples", "first", "last", "exclusive"),
    [
        ({}, None, None, None),
        ({"Kp": [0, 21], "ap": [3]}, 0, 21, 24),
        ({"Ap": [0, 24]}, 0, 24, 48),
        # The daily product ends later even though its last timestamp is earlier.
        ({"ap": [3, 15], "Ap": [0]}, 0, 15, 24),
        # The daily product stops the day before the last three-hour record.
        ({"Ap": [0], "Kp": [21, 30]}, 0, 30, 33),
    ],
)
def test_last_sample_and_exclusive_source_end(
    console_factory, monkeypatch, samples, first, last, exclusive
):
    from datetime import UTC, datetime, timedelta

    def stamp(hour):
        if hour is None:
            return None
        value = datetime(2024, 12, 31, tzinfo=UTC) + timedelta(hours=hour)
        return value.strftime("%Y-%m-%dT%H:%M:%SZ")

    def synthetic(request):
        key = request.url.params["index"]
        times = [stamp(h) for h in samples[key]]
        return httpx.Response(
            200,
            json={"datetime": times, key: [3] * len(times), "status": ["def"] * len(times)},
        )

    calls = mock_http(monkeypatch, synthetic)
    client = console_factory().client
    for name in samples:
        code, job = client.post(
            "/api/sync",
            {
                "source": "gfz",
                "product_id": name,
                "mode": "online",
                "start": stamp(0),
                "end": stamp(48),
            },
        )
        assert code == 202
        assert wait_job(client, job["id"])["status"] == "completed"
    assert len(calls) == len(samples)
    code, overview = client.get("/api/sync/overview")
    assert code == 200
    source = next(row for row in overview["sources"] if row["source"] == "gfz")
    assert source["rows"] == sum(map(len, samples.values()))
    assert source["first_utc"] == stamp(first)
    assert source["last_utc"] == stamp(last)
    assert source["end_utc"] == stamp(exclusive)


def test_sync_empty_response_is_not_counted_as_download(console_factory, monkeypatch, tmp_path):
    from thermodensity.core.config import AppSettings

    def synthetic(request):
        key = request.url.params["index"]
        times = [] if key == "Kp" else ["2025-01-01T00:00:00Z"]
        return httpx.Response(
            200, json={"datetime": times, key: [3] * len(times), "status": ["def"] * len(times)}
        )

    mock_http(monkeypatch, synthetic)
    client = console_factory(
        AppSettings(data_root=tmp_path, sync_min_request_interval_seconds=0)
    ).client
    code, job = client.post(
        "/api/sync/batch",
        {"source": "gfz", "mode": "full", "start": "2025-01-01T00:00Z", "end": "2025-01-01T03:00Z"},
    )
    assert code == 202
    terminal = wait_job(client, job["id"])
    result = terminal["result"]
    assert result["summary"]["downloaded"] == 4
    assert result["summary"]["empty"] == 1 and result["summary"]["failed"] == 0
    assert not result["complete"]
    assert result["targets"]["rows"][0][2:4] == ["未返回观测", 0]
    assert "Kp" in result["targets"]["rows"][0][4]
    assert "未返回观测" in terminal["message"]


def test_slow_download_does_not_block_overview_or_cancellation(console_factory, monkeypatch):
    from threading import Event

    entered, release = Event(), Event()

    def slow(request):
        entered.set()
        assert release.wait(5)
        return httpx.Response(200, json={"datetime": [], "Kp": []})

    mock_http(monkeypatch, slow)
    client = console_factory().client
    code, job = client.post(
        "/api/sync",
        {
            "source": "gfz",
            "product_id": "Kp",
            "mode": "manual",
            "start": "2025-01-01T00:00Z",
            "end": "2025-01-01T03:00Z",
        },
    )
    assert code == 202
    try:
        assert entered.wait(3)
        for route in ("/api/overview", "/api/sync/overview", "/api/sync/coverage"):
            status, body = client.get(route)
            assert status == 409 and "后台任务" in body["error"]
        active = client.get("/api/job")[1]["job"]
        assert active["stage"] == "synchronizing" and "kp.gfz.de" in active["message"]
        assert client.post("/api/job/cancel", {"id": job["id"]})[0] == 200
    finally:
        release.set()
    assert wait_job(client, job["id"])["status"] == "cancelled"
    assert client.get("/api/sync/overview")[0] == 200
