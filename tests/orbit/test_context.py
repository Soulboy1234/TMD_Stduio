"""Synthetic observation tables only; never access live providers or user data."""

from datetime import UTC, datetime, timedelta
from threading import Event
from unittest.mock import Mock

import pandas as pd
import pytest

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.services.orbit_context import observation_context

START = datetime(2025, 1, 1, tzinfo=UTC)


def records(count=6):
    return pd.DataFrame(
        [
            {
                "time_utc": START + timedelta(minutes=i),
                "parameter": "AE",
                "source": "offline-fixture",
                "product_id": "minute_ae",
                "cadence_seconds": 60,
                "unit": "nT",
                "value": i * 10.0,
                "quality_flag": "valid",
                "processing_level": "definitive",
                "version_code": "fixture-v1",
                "revision_id": i + 1,
                "sha256": "a" * 64,
                "source_url": "https://example.test/offline-fixture",
            }
            for i in range(count)
        ]
    )


def test_context_preserves_times_products_quality_gaps_and_provenance():
    frame = records()
    frame.loc[2, "quality_flag"] = "suspect"
    # An absent timestamp and a second source remain distinguishable.
    second = frame.iloc[[0]].copy()
    second["source"] = "second-fixture"
    frame = pd.concat([frame.drop(index=4), second], ignore_index=True)
    data = Mock()
    data.query_dataframe.return_value = frame
    result = observation_context(data, START, START + timedelta(minutes=5), Event())
    window = data.query_dataframe.call_args.args[0]
    assert window.contains(START + timedelta(minutes=5))
    assert data.query_dataframe.call_args.kwargs["parameters"] == ("AE", "SYM-H", "F10.7")
    assert len(result["series"]) == 2
    line = result["series"][0]
    assert line["valid_count"] == 4
    points = line["points"]
    assert [p["elapsed_s"] for p in points] == [0, 60, 120, 180, 300]
    assert points[2]["value"] is None and points[2]["quality"] == "suspect"
    assert points[3]["break_before"] and points[4]["break_before"]
    assert points[-1]["version"] == "fixture-v1"
    assert points[-1]["file_sha256"] == "a" * 64
    assert line["source_urls"] == ["https://example.test/offline-fixture"]
    assert result["missing"] == ["SYM-H", "F10.7"]


def test_context_thinning_preserves_extrema_and_hidden_gaps():
    frame = records(100)
    frame.loc[31, "value"] = 10000
    frame.loc[46, "value"] = None
    data = Mock()
    data.query_dataframe.return_value = frame
    end = START + timedelta(minutes=100)
    result = observation_context(data, START, end, Event(), budget=8)
    line = result["series"][0]
    points = line["points"]
    assert len(points) <= 8 and line["original_count"] == 100
    assert points[0]["elapsed_s"] == 0 and points[-1]["elapsed_s"] == 99 * 60
    assert 10000 in [p["value"] for p in points]
    assert next(p for p in points if p["elapsed_s"] > 46 * 60)["break_before"]
    full = observation_context(data, START, end, Event(), budget=None)
    assert len(full["series"][0]["points"]) == 100


def test_context_empty_and_cancellation():
    data = Mock()
    data.query_dataframe.return_value = records().iloc[:0]
    result = observation_context(data, START, START, Event())
    assert result["missing"] == ["AE", "SYM-H", "F10.7"] and result["series"] == []
    cancelled = Event()
    cancelled.set()
    with pytest.raises(SimulationCancelled):
        observation_context(data, START, START, cancelled)
    # Cancellation before reading never queries the database again.
    assert data.query_dataframe.call_count == 1
