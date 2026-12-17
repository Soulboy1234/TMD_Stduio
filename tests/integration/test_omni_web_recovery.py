"""Offline failed HAPI → official-format mock → archive/revision/coverage readback."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from thermodensity.data.providers.omni import OmniProvider
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService, SyncMode, SyncPolicy
from thermodensity.data.types import TimeWindow
from thermodensity.models.drivers.database import DatabaseDriverReader
from thermodensity.services.data_service import DataService


def test_fallback_is_archived_under_same_minute_product_with_actual_source_url(tmp_path):
    fixture = (
        Path(__file__).parents[1] / "fixtures/space_weather/omni_high_res_synthetic.html"
    ).read_bytes()
    repo = ObservationRepository(tmp_path / "observations.duckdb")
    provider = OmniProvider()
    product = provider.products[1]
    t = datetime(2024, 2, 29, 12, tzinfo=UTC)
    window = TimeWindow(t, t + timedelta(minutes=1))
    calls = []

    def handler(request):
        calls.append(request)
        if request.url.host == "cdaweb.gsfc.nasa.gov":
            raise httpx.ConnectTimeout("fixture TLS timeout", request=request)
        return httpx.Response(200, content=fixture)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        service = DataSynchronizationService(
            repo, tmp_path, client, (provider,), policy=SyncPolicy(min_request_interval=0)
        )
        result = service.synchronize(product, window, parameters=("SYM-H",), mode=SyncMode.ONLINE)
        assert result.after.complete and result.jobs[0].attempts == 1
        assert len(calls) == 2
        assert not service.synchronize(
            product, window, parameters=("SYM-H",), mode=SyncMode.ONLINE
        ).jobs
    frame = repo.query(window)
    assert len(frame) == 15
    assert set(frame.product_id) == {"OMNI_HRO_1MIN"} and set(frame.cadence_seconds) == {60}
    assert all("omniweb.gsfc.nasa.gov" in str(u) for u in frame.source_url)
    assert frame[frame.parameter == "proton_density"].unit.item() == "cm-3"
    assert frame[frame.parameter == "bx_gsm"].coordinate_system.item() == "GSM"
    assert all((tmp_path / p).read_bytes() == fixture for p in frame.raw_path)
    resolved = DatabaseDriverReader(DataService(repo), None).read(
        product, "SYM-H", [t], "nT", synchronize=False
    )
    assert resolved.values[t] == -6
    assert resolved.sources[0].source_url.startswith("https://omniweb.gsfc.nasa.gov/")
    assert resolved.sources[0].observation_revision_ids


def test_omni_fill_is_missing_but_only_new_gaps_and_expired_recent_values_are_requested(tmp_path):
    """Synthetic OMNI daily, including adjacent absent and explicitly filled samples."""
    from thermodensity.data.providers.omni_daily import DAILY_PRODUCT

    start = datetime(2024, 1, 1, tzinfo=UTC)
    now = start + timedelta(days=3)
    calls = []

    def handler(request):
        day = int(request.url.params["start_date"][-2:])
        calls.append(day)
        body = (
            "Listing for omni2_daily data from fixture<pre>Selected parameters:\n"
            "1 f10.7_index\nYEAR DOY HR 1\n"
            f"2024 {day:03} 0 999.9\n</pre>"
        )
        return httpx.Response(200, text=body)

    repo = ObservationRepository(tmp_path / "test.duckdb")
    first = TimeWindow(start, start + timedelta(days=1))
    both = TimeWindow(start, start + timedelta(days=2))
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        service = DataSynchronizationService(
            repo,
            tmp_path,
            client,
            (OmniProvider(),),
            policy=SyncPolicy(min_request_interval=0),
            now=lambda: now,
        )

        def fill(window):
            return service.synchronize(DAILY_PRODUCT, window, mode=SyncMode.ONLINE)

        assert not fill(first).after.complete
        patched = fill(both)
        assert calls == [1, 2] and patched.after.missing["F10.7"] == (both,)
        assert not fill(both).jobs
        now += timedelta(days=1)
        assert len(fill(first).jobs) == 1
        now += timedelta(days=60)
        assert not fill(both).jobs
        assert not service.manual_update("omni", DAILY_PRODUCT.product_id, first).after.complete
        assert calls == [1, 2, 1, 1]
        assert repo.query(both).value.isna().all()
