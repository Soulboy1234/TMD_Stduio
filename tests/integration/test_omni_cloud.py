"""Offline NASA HRO recovery. CDF bytes are generated here using synthetic values."""

from calendar import monthrange
from datetime import UTC, datetime, timedelta
from hashlib import sha256

import httpx
import numpy as np
import pytest
from cdflib import cdfepoch, cdfwrite

from thermodensity.core.exceptions import DataFormatError, DownloadError
from thermodensity.data.providers.base import Payload
from thermodensity.data.providers.omni import OmniProvider
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService, SyncMode, SyncPolicy
from thermodensity.data.types import Quality, TimeWindow

BUCKET = "gov-nasa-hdrl-data1.s3.amazonaws.com"
CDA = "cdaweb.gsfc.nasa.gov"
WEB = "omniweb.gsfc.nasa.gov"
START = datetime(2024, 2, 29, tzinfo=UTC)
FIELDS = {
    "BX_GSE": ("nT", 9999.99, -1.23),
    "BY_GSE": ("nT", 9999.99, 2.12),
    "BZ_GSE": ("nT", 9999.99, 3.45),
    "BY_GSM": ("nT", 9999.99, -4.56),
    "BZ_GSM": ("nT", 9999.99, 5.67),
    "flow_speed": ("km/s", 99999.9, 399.9),
    "Vx": ("km/s", 99999.9, -400.1),
    "Vy": ("km/s", 99999.9, 0.0),
    "Vz": ("km/s", 99999.9, 2.0),
    "proton_density": ("n/cc", 999.99, 6.55),
    "T": ("K", 9999999.0, 25601.0),
    "Pressure": ("nPa", 99.99, 1.01),
    "AE_INDEX": ("nT", 99999, 90),
    "SYM_H": ("nT", 99999, -35),
}


def month(tmp_path, minutes=1, start=START, bad=""):
    path = tmp_path / f"fixture-{minutes}-{start.month}-{bad}.cdf"
    source = f"omni_hro_{minutes}min"
    n = monthrange(start.year, start.month)[1] * 1440 // minutes
    epoch = cdfepoch.compute_epoch([start.year, start.month, 1, 0, 0, 0, 0])
    times = epoch + np.arange(n, dtype=float) * 60000 * minutes
    if bad == "time":
        times[1] = times[0]
    with cdfwrite.CDF(path) as c:
        c.write_globalattrs(
            {
                "Logical_source": {
                    0: source.replace("hro", "hro2") if bad == "variant" else source
                },
                "Data_version": {0: "2" if bad == "version" else "1"},
            }
        )
        scalar = {"Num_Elements": 1, "Rec_Vary": True, "Dim_Sizes": [], "Compress": 0}
        c.write_var({**scalar, "Variable": "Epoch", "Data_Type": c.CDF_EPOCH}, var_data=times)
        for name, (unit, fill, sample) in FIELDS.items():
            if bad == "absent" and name == "SYM_H":
                continue
            integer = isinstance(sample, int)
            values = np.full(n, sample, dtype=np.int32 if integer else np.float32)
            values[-1] = fill
            attrs = {
                "DEPEND_0": "Epoch",
                "UNITS": "wrong" if bad == "unit" else unit,
                "FILLVAL": [0 if bad == "fill" else fill, "CDF_INT4" if integer else "CDF_FLOAT"],
            }
            spec = {**scalar, "Variable": name, "Data_Type": c.CDF_INT4 if integer else c.CDF_FLOAT}
            c.write_var(spec, attrs, values[:-1] if bad == "short" else values)
    return path.read_bytes()


def cloud_url(minutes, start=START):
    return (
        f"https://{BUCKET}/spdf/cdaweb/data/omni/omni_cdaweb/hro_{minutes}min/"
        f"{start:%Y}/omni_hro_{minutes}min_{start:%Y%m}01_v01.cdf"
    )


@pytest.mark.parametrize("minutes", [1, 5])
def test_double_timeout_crop_month_archive_and_readback(tmp_path, minutes):
    provider = OmniProvider()
    product = provider.products[1 if minutes == 1 else 2]
    repository = ObservationRepository(tmp_path / "db.duckdb")
    body = month(tmp_path, minutes)
    calls = []

    def handler(request):
        calls.append(request.url.host)
        if request.url.host in {CDA, WEB}:
            raise httpx.ConnectTimeout("fixture handshake", request=request)
        assert str(request.url) == cloud_url(minutes)
        return httpx.Response(200, content=body)

    end = START + timedelta(days=1)
    window = TimeWindow(end - product.step * 2, end)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        service = DataSynchronizationService(
            repository,
            tmp_path,
            client,
            (provider,),
            policy=SyncPolicy(min_request_interval=0, max_attempts=1),
        )
        result = service.synchronize(product, window, mode=SyncMode.ONLINE)
        assert calls == [CDA, WEB, BUCKET]
        assert result.jobs[0].rows == 30 and not result.after.complete
        assert not service.synchronize(product, window, mode=SyncMode.ONLINE).jobs
    frame = repository.query(TimeWindow(START, end + product.step))
    assert len(frame) == 30 and set(frame.product_id) == {product.product_id}
    assert set(frame.source_url) == {cloud_url(minutes)}
    assert set(frame.sha256) == {sha256(body).hexdigest()}
    assert (tmp_path / frame.raw_path.iloc[0]).read_bytes() == body
    assert set(frame.cadence_seconds) == {60 * minutes}
    assert set(frame.time_utc) == {window.start, end - product.step}
    first = frame[frame.time_utc == window.start].set_index("parameter")
    assert first.loc["bx_gsm"].quality_flag == Quality.DERIVED
    assert first.loc["bx_gsm"].value == first.loc["bx_gse"].value == -1.23
    assert first.loc["by_gsm"].value == -4.56 and first.loc["bz_gse"].value == 3.45
    assert first.loc["vy_gse"].value == 0 and first.loc["proton_density"].value == 6.55
    assert first.loc["AE"].value == 90 and first.loc["SYM-H"].value == -35
    assert all("CDF" in s for s in first.conversion)
    last = frame[frame.time_utc == end - product.step]
    assert last.value.isna().all() and set(last.quality_flag) == {Quality.FILL_VALUE}


@pytest.mark.parametrize(
    "bad", ["variant", "version", "time", "unit", "fill", "absent", "short", "html"]
)
def test_cloud_rejects_wrong_product_schema_or_times(tmp_path, bad):
    provider = OmniProvider()
    body = b"<html>unavailable</html>" if bad == "html" else month(tmp_path, 5, bad=bad)
    data = Payload("data", cloud_url(5), body, {})
    with pytest.raises(DataFormatError, match="CDF"):
        provider.parse(
            provider.products[2], TimeWindow(START, START + timedelta(minutes=5)), (data,)
        )


def test_cloud_requires_both_official_routes_to_be_unreachable():
    provider = OmniProvider(daily_endpoint="https://example.invalid/cgi")
    calls = []

    def fetch(url, params, role):
        calls.append(url)
        raise DownloadError("fixture", endpoint_unavailable=True)

    with pytest.raises(DownloadError, match="fixture"):
        provider.download(provider.products[1], TimeWindow(START, START + timedelta(days=1)), fetch)
    assert calls == [f"https://{CDA}/hapi/info", "https://example.invalid/cgi"]


def test_cross_month_keeps_two_raw_files_and_rechecks_on_new_sync(tmp_path):
    provider = OmniProvider()
    product = provider.products[2]
    boundary = datetime(2025, 1, 1, tzinfo=UTC)
    window = TimeWindow(boundary - product.step, boundary + product.step)
    urls = [cloud_url(5, window.start), cloud_url(5, boundary)]
    blobs = {
        url: month(tmp_path, 5, d) for url, d in zip(urls, [window.start, boundary], strict=True)
    }
    calls = []

    def handler(request):
        calls.append(request.url.host)
        if request.url.host in {CDA, WEB}:
            raise httpx.ConnectTimeout("fixture", request=request)
        return httpx.Response(200, content=blobs[str(request.url)])

    repo = ObservationRepository(tmp_path / "db.duckdb")
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        svc = DataSynchronizationService(
            repo, tmp_path, client, (provider,), policy=SyncPolicy(min_request_interval=0)
        )
        result = svc.synchronize(product, window, mode=SyncMode.ONLINE)
        assert [j.rows for j in result.jobs] == [15, 15]
        assert calls == [CDA, WEB, BUCKET] * 2
        assert not svc.synchronize(product, window, mode=SyncMode.ONLINE).jobs
        assert not svc.synchronize(product, window).jobs
        assert calls == [CDA, WEB, BUCKET] * 2
        svc.manual_update("omni", product.product_id, TimeWindow(boundary, window.end))
        assert calls == [CDA, WEB, BUCKET] * 3
    frame = repo.query(window, revisions=True).sort_values("time_utc")
    assert len(frame) == 30 and list(frame.source_url.unique()) == urls
    assert frame.iloc[0].quality_flag == Quality.FILL_VALUE and frame.iloc[-1].value is not None


@pytest.mark.parametrize("failure", ["custom", "status", "size", "redirect", "invalid", "missing"])
def test_archive_boundaries_on_failure(tmp_path, failure):
    endpoint = "https://custom.invalid/cgi" if failure == "custom" else f"https://{WEB}/cgi/nx1.cgi"
    provider = OmniProvider(daily_endpoint=endpoint)
    p = provider.products[1]
    w = TimeWindow(START, START + p.step)
    calls = []

    def handler(req):
        calls.append(req.url.host)
        if req.url.host == CDA and failure == "status":
            return httpx.Response(403)
        if req.url.host in {CDA, WEB, "custom.invalid"}:
            raise httpx.ConnectTimeout("fixture timeout", request=req)
        if failure == "redirect":
            return httpx.Response(302, headers={"Location": "https://other.invalid/file"})
        if failure == "missing":
            return httpx.Response(404)
        return httpx.Response(200, content=b"bad cdf")

    repo = ObservationRepository(tmp_path / "db.duckdb")
    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
        svc = DataSynchronizationService(
            repo,
            tmp_path,
            client,
            (provider,),
            policy=SyncPolicy(
                min_request_interval=0,
                retry_backoff=0,
                max_attempts=2 if failure == "missing" else 1,
                max_response_bytes=3 if failure == "size" else 2048,
            ),
        )
        result = svc.synchronize(p, w, mode=SyncMode.ONLINE)
    assert result.jobs[0].error and not result.after.complete and repo.query(w).empty
    if failure == "custom":
        assert calls == [CDA, "custom.invalid"]
    elif failure == "status":
        assert calls == [CDA]
    elif failure == "missing":
        assert calls == [CDA, WEB, BUCKET, CDA, WEB]
        assert "404" in result.jobs[0].error
    else:
        assert calls == [CDA, WEB, BUCKET]
        assert (
            "exceeds 3 bytes" if failure == "size" else "302" if failure == "redirect" else "CDF"
        ) in result.jobs[0].error
