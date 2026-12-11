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
