from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from thermodensity.core.exceptions import DataFormatError
from thermodensity.data.providers.base import Payload
from thermodensity.data.providers.kyoto_hapi import KyotoHapiProvider
from thermodensity.data.types import ProcessingLevel, Quality, TimeWindow

FIXTURES = Path(__file__).parents[1] / "fixtures" / "space_weather"
T0 = datetime(2024, 1, 1, tzinfo=UTC)
WINDOW = TimeWindow(T0, T0 + timedelta(hours=3))


def test_kyoto_dst_hour_label_versions_and_fills() -> None:
    provider = KyotoHapiProvider()
    dst, hour_ae, minute_ae, sym_h = provider.products
    assert (hour_ae.product_id, hour_ae.parameters) == ("hour_ae", ("AE",))
    assert (minute_ae.cadence_seconds, minute_ae.parameters) == (60, ("AE",))
    assert (sym_h.product_id, sym_h.parameters) == ("min_asysym", ("SYM-H",))

    def fetch(url, params, role):
        assert params["id"] == "hour_dst"
        if role == "info":
            return Payload(role, url, (FIXTURES / "kyoto_dst_info.json").read_bytes(), {})
        assert params["parameters"] == "dstValue,versionCode"
        assert params["time.min"] == "2024-01-01T00:29:30Z"
        assert params["time.max"] == "2024-01-01T03:29:30Z"
        return Payload(role, url, (FIXTURES / "kyoto_dst.csv").read_bytes(), {})

    rows = provider.parse(dst, WINDOW, provider.download(dst, WINDOW, fetch))
    assert [r.time_utc for r in rows] == [T0 + timedelta(hours=i) for i in range(3)]
    assert [r.value for r in rows] == [-10, None, 0]
    assert rows[1].quality_flag == Quality.FILL_VALUE
    assert rows[0].raw_time == "2024-01-01T00:29:30.000Z"
    assert [(r.version_code, r.processing_level) for r in rows] == [
        ("20", ProcessingLevel.DEFINITIVE),
        ("10", ProcessingLevel.PROVISIONAL),
        ("01", ProcessingLevel.QUICKLOOK),
    ]


def test_kyoto_rejects_inconsistent_hour_label() -> None:
    provider = KyotoHapiProvider()
    info = Payload(
        "info", "https://example.test", (FIXTURES / "kyoto_dst_info.json").read_bytes(), {}
    )
    data = Payload("data", "https://example.test", b"2024-01-01T00:00:00Z,0,20\n", {})
    with pytest.raises(DataFormatError, match="off-cadence"):
        provider.parse(provider.products[0], WINDOW, (info, data))
