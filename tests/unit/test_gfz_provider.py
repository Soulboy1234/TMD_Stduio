from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from thermodensity.core.exceptions import DataFormatError
from thermodensity.data.providers.base import Payload
from thermodensity.data.providers.gfz import GfzProvider
from thermodensity.data.types import ProcessingLevel, Quality, TimeWindow

START = datetime(2024, 1, 1, tzinfo=UTC)
WINDOW = TimeWindow(START, START + timedelta(hours=9))


def test_gfz_kp_status_zero_fill_and_request_boundary() -> None:
    provider = GfzProvider()
    product = provider.products[0]
    fixture = Path(__file__).parents[1] / "fixtures" / "space_weather" / "gfz_kp.json"

    def fetch(url, params, role):
        assert params["index"] == "Kp"
        assert params["start"] == "2024-01-01T00:00:00Z"
        assert params["end"] == "2024-01-01T08:59:59Z"
        return Payload(role, url, fixture.read_bytes(), {})

    rows = provider.parse(product, WINDOW, provider.download(product, WINDOW, fetch))
    assert [(r.value, r.quality_flag, r.processing_level) for r in rows] == [
        (0.0, Quality.VALID, ProcessingLevel.DEFINITIVE),
        (None, Quality.FILL_VALUE, ProcessingLevel.PROVISIONAL),
        (4.667, Quality.VALID, ProcessingLevel.PROVISIONAL),
    ]
    assert provider.products[1].parameters == ("ap",)
    assert provider.products[1].cadence_seconds == 10800
    assert provider.products[2].parameters == ("Ap",)
    assert provider.products[2].cadence_seconds == 86400


def test_gfz_rejects_inconsistent_vectors() -> None:
    provider = GfzProvider()
    payload = Payload(
        "data", "https://example.test", b'{"datetime":["2024-01-01T00:00:00Z"],"Kp":[]}', {}
    )
    with pytest.raises(DataFormatError, match="array lengths"):
        provider.parse(provider.products[0], WINDOW, (payload,))


def test_gfz_ap_specific_status_field() -> None:
    provider = GfzProvider()
    payload = Payload(
        "data",
        "https://example.test",
        (b'{"datetime":["2024-01-01T00:00:00Z"],"Ap":[6],"Apstatus":["def"]}'),
        {},
    )
    (row,) = provider.parse(provider.products[2], WINDOW, (payload,))
    assert row.parameter == "Ap"
    assert row.processing_level == ProcessingLevel.DEFINITIVE
