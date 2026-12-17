"""OMNI2 hourly listing contract, with synthetic values and NASA field labels."""

from datetime import UTC, datetime, timedelta

import pytest

from thermodensity.core.exceptions import DataFormatError, DownloadError
from thermodensity.data.providers.base import Payload
from thermodensity.data.providers.omni import OmniProvider
from thermodensity.data.types import Quality, TimeWindow

T = datetime(2024, 2, 29, 12, tzinfo=UTC)
WINDOW = TimeWindow(T, T + timedelta(hours=1))
HEADER = """Listing for omni2 data from 20240229 to 20240229<pre>Selected parameters:
 1 BX, nT (GSE, GSM)
 2 BY, nT (GSE)
 3 BZ, nT (GSE)
 4 BY, nT (GSM)
 5 BZ, nT (GSM)
 6 SW Plasma Temperature, K
 7 SW Proton Density, N/cm^3
 8 SW Plasma Speed, km/s
 9 Flow pressure
10 Kp index
11 Dst-index, nT
12 AE-index, nT
13 ap_index, nT
14 f10.7_index

YEAR DOY HR 1 2 3 4 5 6 7 8 9 10 11 12 13 14
"""
ROW = "2024 060 12 1 2 3 4 5 34000. 6.5 435. 1.33 27 -35 265 12 117.2\n"


def parse(text):
    provider = OmniProvider()
    payload = Payload("data", "fixture", (text + "</pre>").encode(), {})
    return provider.parse(provider.products[0], WINDOW, (payload,))


def test_hourly_route_crop_utc_and_kp():
    provider = OmniProvider()
    product = provider.products[0]
    calls = []

    def fetch(url, params, role):
        calls.append(url)
        if "cdaweb" in url:
            raise DownloadError("synthetic handshake error", endpoint_unavailable=True)
        assert params["spacecraft"] == "omni2" and params["res"] == "hour"
        assert params["start_date"] == params["end_date"] == "20240229"
        assert params.get_list("vars") == "12 13 14 15 16 22 23 24 28 38 40 41 49 50".split()
        page = HEADER + ROW.replace("060 12", "060 11") + ROW + ROW.replace("060 12", "060 13")
        return Payload(role, url, (page + "</pre>").encode(), {})

    payloads = provider.download(product, WINDOW, fetch)
    rows = provider.parse(product, WINDOW, payloads)
    assert len(calls) == 2 and len(rows) == 15
    assert all(r.raw_time == "2024 060 12" and r.time_utc == T for r in rows)
    assert all("OMNIWeb" in r.conversion for r in rows)
    fields = {r.parameter: r for r in rows}
    assert fields["bx_gsm"].quality_flag == Quality.DERIVED
    assert fields["Kp"].raw_value == "27" and fields["Kp"].value == 8 / 3
    assert {k: r.value for k, r in fields.items() if k != "Kp"} == {
        "bx_gse": 1,
        "by_gse": 2,
        "bz_gse": 3,
        "bx_gsm": 1,
        "by_gsm": 4,
        "bz_gsm": 5,
        "sw_speed": 435,
        "proton_density": 6.5,
        "proton_temperature": 34000,
        "flow_pressure": 1.33,
        "AE": 265,
        "Dst": -35,
        "ap": 12,
        "F10.7": 117.2,
    }


def test_all_hourly_fill_tokens_remain_missing():
    rows = parse(
        HEADER
        + "2024 060 12 "
        + "999.9 " * 5
        + "9999999. 999.9 9999. 99.99 99 99999 9999 999 999.9\n"
    )
    assert len(rows) == 15
    assert all(row.value is None and row.quality_flag == Quality.FILL_VALUE for row in rows)


@pytest.mark.parametrize(
    "text",
    [
        HEADER.replace("omni2 ", "omni2_daily ") + ROW,
        "Listing for omni_min data " + HEADER + ROW,
        HEADER.replace("nT (GSM)", "nT (GSE)") + ROW,
        HEADER.replace("km/s", "m/s") + ROW,
        HEADER.replace("13 14", "14 13") + ROW,
        HEADER + ROW * 2,
        HEADER + ROW.replace("060 12", "367 12"),
        HEADER + ROW.replace("060 12", "060 24"),
        HEADER + ROW.replace("117.2", ""),
        HEADER.replace("YEAR DOY HR", "YYYY DOY HR MN") + ROW,
    ],
)
def test_hourly_rejects_wrong_dataset_schema_or_time(text):
    with pytest.raises(DataFormatError):
        parse(text)


@pytest.mark.parametrize("custom", [True, False])
def test_hourly_fallback_requires_official_cdaweb_connection_failure(custom):
    provider = OmniProvider("https://example.invalid/hapi") if custom else OmniProvider()
    calls = []

    def fetch(url, params, role):
        calls.append(url)
        raise DownloadError("synthetic", endpoint_unavailable=custom)

    with pytest.raises(DownloadError):
        provider.download(provider.products[0], WINDOW, fetch)
    assert len(calls) == 1
