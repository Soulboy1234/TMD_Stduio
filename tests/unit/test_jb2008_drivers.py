from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from thermodensity.core.exceptions import DataFormatError
from thermodensity.data.providers.base import Payload
from thermodensity.data.providers.jb2008_drivers import JB2008DriverProvider
from thermodensity.data.types import ProcessingLevel, TimeWindow

FIXTURES = Path(__file__).parents[1] / "fixtures" / "space_weather"
T0 = datetime(2024, 1, 1, tzinfo=UTC)


def test_solf_and_dtc_read_distinct_drivers() -> None:
    provider = JB2008DriverProvider()
    solar, dtc = provider.products

    def fetch(url, params, role):
        assert params == {}
        fixture = "solfsmy_sample.txt" if url.endswith("SOLFSMY.TXT") else "dtcfile_sample.txt"
        return Payload(role, url, (FIXTURES / fixture).read_bytes(), {})

    daily = TimeWindow(T0, T0 + timedelta(days=1))
    rows = provider.parse(solar, daily, provider.download(solar, daily, fetch))
    assert {r.parameter: r.value for r in rows} == {
        "F10.7": 101,
        "F10.7_81d": 102,
        "S10.7": 103,
        "S10.7_81d": 104,
        "M10.7": 105,
        "M10.7_81d": 106,
        "Y10.7": 107,
        "Y10.7_81d": 108,
    }
    assert all(r.time_utc == T0 and r.processing_level == ProcessingLevel.UNKNOWN for r in rows)
    assert all(r.version_code == "8_1_0" for r in rows)
    assert [r.source_flag for r in rows] == list("11BB1111")
    hourly = TimeWindow(T0 + timedelta(hours=3), T0 + timedelta(hours=5))
    temps = provider.parse(dtc, hourly, provider.download(dtc, hourly, fetch))
    assert [(r.parameter, r.value) for r in temps] == [("dTc", 3), ("dTc", 4)]


def test_solf_rejects_mismatched_julian_day() -> None:
    provider = JB2008DriverProvider()
    data = Payload("data", "https://example.test", b"2024 001 2460312.0 1 2 3 4 5 6 7 8\n", {})
    with pytest.raises(DataFormatError, match="Julian"):
        provider.parse(provider.products[0], TimeWindow(T0, T0 + timedelta(days=1)), (data,))


def test_solf_marks_explicit_source_interpolation_without_filling_values() -> None:
    from thermodensity.data.types import Quality

    provider = JB2008DriverProvider()
    payload = Payload(
        "data",
        "https://example.test",
        (b"2024 001 2460311.0 80 99 102 103 104 105 106 107 0B61\n"),
        {},
    )
    rows = provider.parse(provider.products[0], TimeWindow(T0, T0 + timedelta(days=1)), (payload,))
    flags = {row.parameter: row.quality_flag for row in rows}
    assert flags["F10.7"] == flags["M10.7"] == Quality.INTERPOLATED
    assert flags["F10.7_81d"] == Quality.VALID
