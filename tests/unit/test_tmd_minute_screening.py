"""Independent minute selections and author-style NaN means; synthetic only."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from thermodensity.core.schemas import SourceRecord
from thermodensity.models.tmd_resnet.screening import FILL_VALUES, screen_history

T = datetime(2025, 1, 1, tzinfo=UTC)
M = timedelta(minutes=1)
BASE = {"bx": 10.0, "by": -5.0, "bz": 0.0, "sw_n": 7.0, "sw_v": 400.0, "sw_t": 30000.0}
BOUNDS = {
    "bx": (-1000, 1000),
    "by": (-1000, 1000),
    "bz": (-1000, 1000),
    "sw_n": (1e-10, 1000),
    "sw_v": (0, 3000),
    "sw_t": (1e-10, 1e8),
}


def minutes(name):
    end = T - 8 * M
    return {end - i * M: BASE[name] for i in range(3421)}


@pytest.mark.parametrize("name", list(BASE))
def test_screen_before_hour_mean_matches_independent_valid_sample_mean(name):
    values = minutes(name)
    end = T - 8 * M
    values[end - 20 * M] = float(np.float32(FILL_VALUES[name]))
    values[end - 30 * M] = np.nan
    values[end - 40 * M] = BASE[name] + 2
    result = screen_history(values, (T,), name, BOUNDS[name], ())
    expected = [BASE[name]]
    for a, b in [(0, 3), (3, 6), (6, 9), (9, 12), (12, 33), (33, 57)]:
        selected = [
            v
            for t, v in values.items()
            if end - timedelta(hours=b) <= t < end - timedelta(hours=a)
            and t not in {end - 20 * M, end - 30 * M}
        ]
        expected.append(np.mean(selected))
    np.testing.assert_allclose(result.values[T], expected, rtol=1e-12, atol=1e-12)
    assert result.statistics["valid_counts"] == [[1, 178, 180, 180, 180, 1260, 1440]]
    assert result.statistics["excluded_counts"] == [[0, 2, 0, 0, 0, 0, 0]]
    assert result.statistics["excluded_by_reason"] == {"fill_value": 1, "nonfinite": 1}
    assert end - 20 * M not in result.used and end - 30 * M not in result.used


@pytest.mark.parametrize("name", ["sw_n", "sw_v", "sw_t"])
def test_nonpositive_physical_minute_is_excluded_and_invalid_current_is_an_error(name):
    values = minutes(name)
    end = T - 8 * M
    values[end - 10 * M] = 0
    values[end - 11 * M] = -1
    result = screen_history(values, (T,), name, BOUNDS[name], ())
    assert result.statistics["excluded_by_reason"] == {"nonpositive": 2}
    assert result.values[T][1] == pytest.approx(BASE[name], rel=1e-12, abs=0)
    values[end] = 0
    with pytest.raises(ValueError, match="current minute.*no valid"):
        screen_history(values, (T,), name, BOUNDS[name], ())


def test_quality_suspect_is_filtered_but_real_storm_field_is_not_sigma_clipped():
    values = minutes("bz")
    end = T - 8 * M
    values[end - 20 * M] = 500
    values[end - 21 * M] = -100
    suspect = end - 22 * M
    values[suspect] = 900
    source = SourceRecord(
        "omni",
        "OMNI_HRO_1MIN",
        quality_flags=("suspect",),
        source_time_tags=(suspect,),
        observation_revision_ids=(1,),
    )
    result = screen_history(values, (T,), "bz", BOUNDS["bz"], (source,))
    assert result.excluded == {suspect: "suspect"}
    assert result.values[T][1] == pytest.approx(400 / 179, rel=1e-12, abs=0)


def test_empty_window_fails_and_one_valid_minute_uses_author_nanmean_rule():
    values = minutes("bx")
    end = T - 8 * M
    for i in range(1, 181):
        values[end - i * M] = np.nan
    with pytest.raises(ValueError, match="history window 1.*no valid"):
        screen_history(values, (T,), "bx", BOUNDS["bx"], ())
    values[end - 20 * M] = 12
    result = screen_history(values, (T,), "bx", BOUNDS["bx"], ())
    assert result.values[T][1] == 12 and result.statistics["valid_counts"][0][1] == 1


def test_wrong_cadence_and_absent_minute_are_not_interpolated():
    values = minutes("sw_n")
    del values[min(values)]
    with pytest.raises(ValueError, match="missing minute labels"):
        screen_history(values, (T,), "sw_n", BOUNDS["sw_n"], ())
    values = minutes("sw_n")
    values[T + timedelta(seconds=30)] = 2
    with pytest.raises(ValueError, match="native 1 minute"):
        screen_history(values, (T,), "sw_n", BOUNDS["sw_n"], ())


def test_current_fill_error_identifies_source_quality_and_delayed_model_time():
    values = minutes("bx")
    end = T - 8 * M
    values[end] = np.nan
    source = SourceRecord(
        "omni",
        "OMNI_HRO_1MIN",
        quality_flags=("fill_value",),
        source_time_tags=(end,),
    )
    with pytest.raises(ValueError) as error:
        screen_history(values, (T,), "bx", BOUNDS["bx"], (source,))
    message = str(error.value)
    assert f"[{end.isoformat()}, {(end + M).isoformat()})" in message
    assert "excluded: fill_value=1" in message
    assert f"model UTC={T.isoformat()} (OMNI delay=8min)" in message


def test_small_valid_temperatures_survive_large_earlier_window():
    values = minutes("sw_t")
    end = T - 8 * M
    for i in range(181):
        values[end - i * M] = 1e-9
    result = screen_history(values, (T,), "sw_t", BOUNDS["sw_t"], ())
    np.testing.assert_allclose(result.values[T][:2], [1e-9, 1e-9], rtol=1e-14, atol=0)
