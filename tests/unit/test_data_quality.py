from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

import numpy as np
import pytest

from thermodensity.core.exceptions import DataFormatError
from thermodensity.core.schemas import utc_array
from thermodensity.data.quality import normalize
from thermodensity.data.types import Quality, TimeWindow, parse_utc

T0 = datetime(2024, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize(
    ("raw", "quality", "value"),
    [
        (None, Quality.MISSING, None),
        (" ", Quality.MISSING, None),
        ("NaN", Quality.MISSING, None),
        ("Inf", Quality.SUSPECT, None),
        ("999.900", Quality.FILL_VALUE, None),
        ("-1", Quality.SUSPECT, None),
        ("0", Quality.VALID, 0),
    ],
)
def test_source_fill_vs_missing_suspect_and_real_zero(raw, quality, value) -> None:
    result = normalize(T0, "sw_speed", raw, "km/s", fill=(Decimal("999.9"),))
    assert (result.raw_value, result.quality_flag, result.value) == (raw, quality, value)


def test_signed_geomagnetic_values_and_malformed_text() -> None:
    assert normalize(T0, "Dst", "-31", "nT").value == -31
    assert normalize(T0, "SYM-H", "-31", "nT").value == -31
    with pytest.raises(DataFormatError, match="Invalid Dst"):
        normalize(T0, "Dst", "load failed", "nT")


def test_utc_offsets_and_half_open_alignment() -> None:
    assert parse_utc("2024-01-01T08:00:00+08:00") == T0
    with pytest.raises(ValueError, match="timezone-aware"):
        parse_utc("2024-01-01T08:00:00")
    start = datetime(2024, 1, 1, 8, 1, tzinfo=timezone(timedelta(hours=8)))
    end = start + timedelta(hours=2)
    assert TimeWindow(start, end).aligned(3600) == TimeWindow(
        T0 + timedelta(hours=1), T0 + timedelta(hours=3)
    )
    assert TimeWindow(T0 + timedelta(seconds=1), T0 + timedelta(seconds=2)).aligned(60) is None


def test_utc_precision_is_checked_before_datetime_truncation() -> None:
    with pytest.raises(ValueError, match="microsecond"):
        parse_utc("2025-01-01T12:00:00.0000001Z")
    with pytest.raises(ValueError, match="microsecond"):
        utc_array(np.datetime64("2025-01-01T12:00:00.0000001"))
    expected = datetime(2025, 1, 1, 12, 0, 0, 1, tzinfo=UTC)
    assert parse_utc("2025-01-01T20:00:00.000001+08:00") == expected
    assert utc_array(np.datetime64("2025-01-01T12:00:00.000001")).item() == expected
    assert parse_utc("2025-01-01T12:00:00.000001000Z") == expected


def test_utc_array_reuses_repeated_section_tags_only_within_one_call() -> None:
    # Synthetic JSON-shaped (time, position, component) tags from a section.
    first = "2024-01-01T08:00:00+08:00"
    second = "2024-01-01T00:00:00.000001Z"
    tags = [[[first, second]] * 180, [[second, first]] * 180]
    later = T0 + timedelta(microseconds=1)
    with patch("thermodensity.core.schemas.parse_utc", wraps=parse_utc) as parse:
        result = utc_array(tags)
        assert parse.call_count == 2
        assert result.tolist() == [[[T0, later]] * 180, [[later, T0]] * 180]
        assert result[0, 0, 0].tzinfo is UTC
        utc_array(tags)
        assert parse.call_count == 4


def test_utc_array_preserves_mixed_inputs_shapes_and_validation() -> None:
    assert utc_array(T0.isoformat()).shape == ()
    assert utc_array([[], []]).shape == (2, 0)
    assert utc_array([T0.isoformat(), T0, np.datetime64("2024-01-01")]).tolist() == [T0] * 3
    assert utc_array([np.array(["2024-01-01"], dtype="datetime64[ns]")]).tolist() == [[T0]]
    with pytest.raises(ValueError, match="microsecond"):
        utc_array([[T0.isoformat(), "2024-01-01T00:00:00.0000001Z"]])
    with pytest.raises(ValueError, match="timezone-aware"):
        utc_array([T0.isoformat(), "2024-01-01T00:00:00"])
