"""Synthetic listings with official schema labels; all requests mocked and offline."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from thermodensity.core.exceptions import DataFormatError, DownloadError
from thermodensity.data.providers.base import Payload, download_http
from thermodensity.data.providers.omni import OmniProvider
from thermodensity.data.types import Quality, TimeWindow

T = datetime(2024, 2, 29, 12, tzinfo=UTC)
LABELS = [
    "BX, nT (GSE, GSM)",
    "BY, nT (GSE)",
    "BZ, nT (GSE)",
    "BY, nT (GSM)",
    "BZ, nT (GSM)",
    "Speed, km/s",
    "Vx Velocity,km/s",
    "Vy Velocity, km/s",
    "Vz Velocity, km/s",
    "Proton Density, n/cc",
    "Proton Temperature, K",
    "Flow pressure, nPa",
    "AE-index, nT",
    "SYM/H, nT",
]
TOKENS = ["1", "2", "3", "4", "5", "400", "-399", "1", "2", "7", "20000", "1.5", "75", "-6"]


def listing(*, tokens=None, minute=0, dataset="omni_min"):

    labels = "\n".join(f"{i} {name}" for i, name in enumerate(LABELS, 1))
    header = "YYYY DOY HR MN " + " ".join(map(str, range(1, 15)))
    row = f"2024 060 12 {minute} " + " ".join(tokens or TOKENS)
    return (
        f"<html>Listing for {dataset} data from fixture<pre>Selected parameters:\n"
        f"{labels}\n\n{header}\n{row}\n</pre></html>"
    ).encode()


def test_official_fallback_keeps_product_fields_cadence_and_sticky_session():
    calls = []

    def handler(request):
        calls.append(request)
        if request.url.host == "cdaweb.gsfc.nasa.gov":
            raise httpx.ConnectTimeout("synthetic TLS failure", request=request)
        assert request.url.host == "omniweb.gsfc.nasa.gov"
        assert request.url.params.get_list("vars") == list(
            map(str, [14, 15, 16, 17, 18, 21, 22, 23, 24, 25, 26, 27, 37, 41])
        )
        assert request.url.params["spacecraft"] == "omni_min"
        return httpx.Response(200, content=listing())

    provider = OmniProvider()
    product = provider.products[1]
    window = TimeWindow(T, T + timedelta(minutes=1))
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:

        def fetch(url, params, role):
            return download_http(client, url, params, role, 100000)

        payloads = provider.download(product, window, fetch)
        rows = provider.parse(product, window, payloads)
        provider.download(product, window, fetch)
    assert len(calls) == 3 and calls[0].url.host == "cdaweb.gsfc.nasa.gov"
    assert all(x.url.host == "omniweb.gsfc.nasa.gov" for x in calls[1:])
    assert set(r.parameter for r in rows) == set(product.parameters)
    values = {r.parameter: r for r in rows}
    assert values["bx_gsm"].value == values["bx_gse"].value == 1
    assert values["bx_gsm"].quality_flag == Quality.DERIVED
    assert values["proton_density"].value == 7 and values["SYM-H"].value == -6
    assert values["proton_density"].raw_unit == "n/cc"
    assert all(r.time_utc == T for r in rows)
    assert "spacecraft=omni_min" in payloads[0].url


@pytest.mark.parametrize(
    "product_index,minutes,spacecraft", [(1, 1, "omni_min"), (2, 5, "omni_5min")]
)
def test_hour_padded_response_crops_to_original_native_window(product_index, minutes, spacecraft):
    provider = OmniProvider()
    provider._prefer_web = True
    product = provider.products[product_index]
    window = TimeWindow(T - timedelta(minutes=minutes), T)

    def fetch(url, params, role):
        assert params["spacecraft"] == spacecraft
        assert params["end_date"] == "2024022911"
        return Payload(role, url, listing(dataset=spacecraft), {})

    assert provider.parse(product, window, provider.download(product, window, fetch)) == ()


def test_fill_and_missing_quality_are_not_silently_replaced():
    provider = OmniProvider()
    p = provider.products[1]
    tokens = list(TOKENS)
    tokens[0] = "9999.990"
    tokens[5] = "99999.9"
    tokens[9] = "999.99"
    tokens[10] = "9999999."
    tokens[12] = "99999"
    rows = provider.parse(
        p,
        TimeWindow(T, T + timedelta(minutes=1)),
        (Payload("data", "fixture", listing(tokens=tokens), {}),),
    )
    values = {r.parameter: r for r in rows}
    for name in ["bx_gse", "bx_gsm", "sw_speed", "proton_density", "proton_temperature", "AE"]:
        assert values[name].value is None and values[name].quality_flag == Quality.FILL_VALUE


@pytest.mark.parametrize(
    "change",
    [
        "labels",
        "columns",
        "cadence",
        "duplicate",
        "html",
        "invalid_minute",
        "field_order",
        "extra_listing",
    ],
)
def test_malformed_or_mixed_schema_rejected(change):
    provider = OmniProvider()
    p = provider.products[2]
    body = listing(dataset="omni_5min")
    if change == "labels":
        body = body.replace(b"BY, nT (GSM)", b"BY, nT (GSE)")
    elif change == "invalid_minute":
        body = listing(minute=60, dataset="omni_5min")
    elif change == "field_order":
        body = body.replace(b"MN 1 2", b"MN 2 1")
    elif change == "extra_listing":
        body += b"<pre>second dataset</pre>"
    elif change == "columns":
        body = body.replace(b"20000 1.5", b"20000")
    elif change == "cadence":
        body = listing(minute=1, dataset="omni_5min")
    elif change == "duplicate":
        body = body.replace(
            b"</pre>",
            listing().split(b"2024 060")[1].split(b"</pre>")[0].join([b"2024 060", b"</pre>"]),
        )
    else:
        body = b"<html>maintenance</html>"
    with pytest.raises(DataFormatError):
        provider.parse(
            p, TimeWindow(T, T + timedelta(minutes=5)), (Payload("data", "fixture", body, {}),)
        )


def test_custom_endpoint_and_nonconnection_errors_do_not_change_transport():
    for endpoint in ["https://fixture.test/hapi", "https://cdaweb.gsfc.nasa.gov/hapi"]:
        p = OmniProvider(endpoint=endpoint)

        def fetch(url, params, role, endpoint=endpoint):
            raise DownloadError(
                "HTTP 400", endpoint_unavailable=endpoint.startswith("https://fixture")
            )

        with pytest.raises(DownloadError, match="HTTP 400"):
            p.download(p.products[1], TimeWindow(T, T + timedelta(minutes=1)), fetch)
        assert not p._prefer_web


def test_other_omni_dataset_is_not_a_transport_substitute():
    provider = OmniProvider()
    with pytest.raises(DataFormatError, match="dataset"):
        provider.parse(
            provider.products[1],
            TimeWindow(T, T + timedelta(minutes=1)),
            (Payload("data", "fixture", listing(dataset="omni_min_def"), {}),),
        )


def test_hapi_and_web_listing_are_numerically_equivalent():
    provider = OmniProvider()
    product = provider.products[1]
    names = [
        "BX_GSE",
        "BY_GSE",
        "BZ_GSE",
        "BY_GSM",
        "BZ_GSM",
        "flow_speed",
        "Vx",
        "Vy",
        "Vz",
        "proton_density",
        "T",
        "Pressure",
        "AE_INDEX",
        "SYM_H",
    ]
    units = ["nT"] * 5 + ["km/s"] * 4 + ["n/cc", "K", "nPa", "nT", "nT"]
    fills = ["9999.99"] * 5 + ["99999.9"] * 4 + ["999.99", "9999999.", "99.99", "99999", "99999"]
    info = {
        "status": {"code": 1200},
        "startDate": T.isoformat(),
        "stopDate": T.isoformat(),
        "parameters": [{"name": "Time", "type": "isotime"}]
        + [
            {"name": name, "type": "double", "units": unit, "fill": fill}
            for name, unit, fill in zip(names, units, fills, strict=True)
        ],
    }
    payloads = (
        Payload("info", "fixture", json.dumps(info).encode(), {}),
        Payload("data", "fixture", (T.isoformat() + "," + ",".join(TOKENS) + "\n").encode(), {}),
    )
    window = TimeWindow(T, T + timedelta(minutes=1))
    native = provider.parse(product, window, payloads)
    backup = provider.parse(product, window, (Payload("data", "fixture", listing(), {}),))

    def signature(rows):
        return sorted((r.time_utc, r.parameter, r.value, r.raw_unit, r.quality_flag) for r in rows)

    assert signature(native) == signature(backup)
