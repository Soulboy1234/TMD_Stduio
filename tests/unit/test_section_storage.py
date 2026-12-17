"""CO-06. Only exact repeats can be represented by one column."""

from datetime import UTC, datetime, timedelta, timezone

import numpy as np
import pytest

from thermodensity.core.result import encode_json
from thermodensity.core.schemas import SimulationRequest
from thermodensity.data.repositories.section_storage import (
    driver_json,
    expand_section,
    section_request,
)


def test_irregular_coordinates_remain_full():
    data = {"altitude_km": [[400]], "latitude_deg": [[0]], "longitude_deg": [[0]]}
    time = np.full((64, 64), datetime(2026, 1, 1, tzinfo=UTC))
    latitude = np.zeros(time.shape)
    latitude[-1, -1] = -0.0
    for _ in range(2):
        request = SimulationRequest(
            model="fixture", time=time, altitude_km=400, latitude=latitude, longitude=0
        )
        assert section_request(request, data) is data
        time[-1, -1] += timedelta(microseconds=1)


def test_driver_vectors_signs_and_distinct_utc_offsets_are_preserved():
    layout = {"shape": (2, 2), "actual_driver_values": [], "driver_time_tags": []}
    data = {"section_broadcast": layout}
    stamp = datetime(2026, 1, 1, tzinfo=UTC)
    tags = np.full((2, 2), stamp)
    tags[0, 1] = stamp.astimezone(timezone(timedelta(hours=8)))
    for key, values in (
        ("actual_driver_values", np.zeros((2, 2, 7))),
        ("actual_driver_values", np.array([[1.0, 1.0], [0.0, -0.0]])),
        ("driver_time_tags", tags),
    ):
        full = values.tolist()
        assert driver_json(data, "test", key, values, full) == encode_json(full)
        assert not layout[key]


@pytest.mark.parametrize(
    "bad",
    [
        {"section_broadcast": {"version": 2}},
        {"section_broadcast": {"version": 1, "shape": [100000, 100000]}},
        {"section_broadcast": {"version": 1, "shape": [2, True]}},
        {"time_utc": [["UTC"], []]},
        {"longitude_deg": [[1]]},
        {},
    ],
)
def test_invalid_layout_fails_before_broadcast(bad):
    data = {
        "section_broadcast": {
            "version": 1,
            "shape": [2, 2],
            "driver_time_tags": ["missing"],
            "actual_driver_values": [],
        },
        "time_utc": [["a"], ["b"]],
        "altitude_km": [[400, 400]],
        "longitude_deg": [[0, 0]],
        "latitude_deg": [[1, 2]],
        **bad,
    }
    with pytest.raises(ValueError, match="剖面历史"):
        expand_section(data, [])
