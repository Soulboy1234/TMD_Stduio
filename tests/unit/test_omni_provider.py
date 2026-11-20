from datetime import UTC, datetime, timedelta
from decimal import Decimal

from thermodensity.data.providers.omni import OmniProvider, decode_omni_kp
from thermodensity.data.types import Quality, TimeWindow


def test_omni_hapi_fills_frames_and_hourly_kp() -> None:
    import json

    from thermodensity.data.providers.base import Payload

    provider = OmniProvider()
    product = provider.products[0]
    start = datetime(2024, 1, 1, tzinfo=UTC)
    window = TimeWindow(start, start + timedelta(hours=1))
    requested = []

    def fetch(url, params, role):
        requested.append(params)
        if role == "info":
            info = {
                "status": {"code": 1200},
                "startDate": "2024-01-01T00:00:00Z",
                "stopDate": "2024-01-01T02:00:00Z",
                "parameters": [
                    {"name": "Time", "type": "isotime"},
                    {"name": "BX_GSE1800", "type": "double", "fill": "999.9", "units": "nT"},
                    {"name": "BY_GSM1800", "type": "double", "fill": "999.9", "units": "nT"},
                    {"name": "BY_GSE1800", "type": "double", "fill": "999.9", "units": "nT"},
                    {"name": "KP1800", "type": "integer", "fill": "99", "units": None},
                    {"name": "AP_INDEX1800", "type": "integer", "fill": "999", "units": "nT"},
                ],
            }
            return Payload(role, url, json.dumps(info).encode(), {})
        return Payload(role, url, b"2024-01-01T00:30:00Z,2.0,-4.0,999.90,47,0\n", {})

    rows = {
        x.parameter: x
        for x in provider.parse(product, window, provider.download(product, window, fetch))
    }
    assert requested[1]["parameters"] == ("BX_GSE1800,BY_GSM1800,BY_GSE1800,KP1800,AP_INDEX1800")
    assert requested[1]["time.min"] == "2024-01-01T00:00:00Z"
    assert requested[1]["time.max"] == "2024-01-01T01:00:00Z"
    assert rows["bx_gse"].time_utc == start
    assert rows["bx_gse"].value == rows["bx_gsm"].value == 2.0
    assert rows["bx_gsm"].quality_flag == Quality.DERIVED
    assert rows["by_gse"].quality_flag == Quality.FILL_VALUE
    assert rows["by_gse"].raw_value == "999.90"
    assert rows["by_gsm"].value == -4
    assert rows["Kp"].value == float(Decimal(14) / 3)
    assert rows["ap"].value == 0
    assert "Ap" not in rows


def test_omni_kp_encoding() -> None:
    assert decode_omni_kp(7) == 2 / 3
    assert decode_omni_kp(10) == 1
    assert decode_omni_kp(13) == 4 / 3
    assert decode_omni_kp(90) == 9


def test_omni_daily_f107_range_and_fill() -> None:
    from pathlib import Path

    from thermodensity.data.providers.base import Payload

    provider = OmniProvider()
    product = provider.products[-1]
    start = datetime(2024, 1, 1, tzinfo=UTC)
    window = TimeWindow(start, start + timedelta(days=2))
    data = (Path(__file__).parents[1] / "fixtures/space_weather/omni_daily.html").read_bytes()

    def fetch(url, params, role):
        assert params["spacecraft"] == "omni2_daily"
        assert params["start_date"] == "20240101"
        assert params["end_date"] == "20240102"
        assert params["vars"] == "50"
        return Payload(role, url, data, {})

    rows = provider.parse(product, window, provider.download(product, window, fetch))
    assert product.cadence_seconds == 86400
    assert [(row.parameter, row.value, row.quality_flag) for row in rows] == [
        ("F10.7", 100.5, Quality.VALID),
        ("F10.7", None, Quality.FILL_VALUE),
    ]
