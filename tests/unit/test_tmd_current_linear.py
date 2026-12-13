"""Synthetic UTC/physical-unit interpolation; partial windows keep original means."""

import numpy as np
import pytest
from test_tmd_minute_screening import BASE, BOUNDS, M, T, minutes

from thermodensity.models.tmd_resnet.screening import FILL_VALUES, screen_history


@pytest.mark.parametrize("name", list(BASE))
def test_two_sided_current_interpolation_does_not_fill_history(name):
    values = minutes(name)
    end = T - 8 * M
    values[end] = FILL_VALUES[name]
    values[end - M] = np.nan
    values[end - 2 * M] = BASE[name] + 2
    values[end + M] = np.nan
    values[end + 2 * M] = FILL_VALUES[name]
    values[end + 3 * M] = BASE[name] + 12
    result = screen_history(values, (T, T + M), name, BOUNDS[name], (), current_linear=True)
    assert result.values[T][0] == pytest.approx(BASE[name] + 6)
    assert result.values[T + M][0] == pytest.approx(BASE[name] + 8)
    assert result.values[T][1] == pytest.approx(BASE[name] + 2 / 179)
    assert result.values[T + M][1] == pytest.approx(BASE[name] + 2 / 178)
    assert result.statistics["valid_counts"][0][:2] == [0, 179]
    assert result.statistics["valid_counts"][1][:2] == [0, 178]
    fill = result.statistics["current_interpolations"][0]
    assert fill["target_utc"] == end
    assert fill["left_utc"] == end - 2 * M and fill["right_utc"] == end + 3 * M
    assert fill["left_weight"] == pytest.approx(0.6)
    assert fill["right_weight"] == pytest.approx(0.4)
    assert fill["quality_flag"] == "interpolated" and fill["bracket_seconds"] == 300
    assert end - 2 * M in result.used and end + 3 * M in result.used
    assert end not in result.used
    assert end + 2 * M not in result.excluded  # irrelevant lookup-only bad minute


def test_missing_current_label_is_filled_and_partial_history_keeps_valid_mean():
    values = minutes("bx")
    end = T - 8 * M
    del values[end]
    values[end + M] = 12
    result = screen_history(values, (T,), "bx", BOUNDS["bx"], (), current_linear=True)
    assert result.values[T][0] == 11
    assert result.excluded[end] == "missing_minute_label"
    group = screen_history(values, (T, T + M), "bx", BOUNDS["bx"], (), current_linear=True)
    assert group.values[T + M][1] == 10  # absent original remains excluded from history
    assert group.statistics["valid_counts"][1][1] == 179
    del values[end - 10 * M]
    partial = screen_history(values, (T,), "bx", BOUNDS["bx"], (), current_linear=True)
    assert partial.values[T][1] == 10
    assert partial.statistics["excluded_by_reason"] == {"missing_minute_label": 2}


def test_no_extrapolation():
    values = minutes("bx")
    values[T - 8 * M] = np.nan
    with pytest.raises(ValueError, match="no valid 1min OMNI bracket.*no extrapolation"):
        screen_history(values, (T,), "bx", BOUNDS["bx"], (), current_linear=True)


@pytest.mark.parametrize("seconds", [0, 30])
def test_long_gap_empty_windows_use_mean_of_linear_minutes(seconds):
    end = T - 8 * M
    stamp = T + seconds * M / 60
    values = {end - 10000 * M: 10, end + 10000 * M: 30}
    result = screen_history(values, (stamp,), "bx", BOUNDS["bx"], (), current_linear=True)
    assert result.values[stamp][0] == pytest.approx(20)
    assert result.values[stamp][1] == pytest.approx(20 - (89.5 if seconds else 90.5) / 1000)
    assert result.used == set(values)
    fills = result.statistics["history_interpolations"]
    assert [f["window_index"] for f in fills] == list(range(1, 7))
    assert all(f["model_time_utc"] == stamp for f in fills)
    assert result.statistics["valid_counts"] == [[0] * 7]
