import numpy as np
import pytest

from thermodensity.compute.comparison import (
    compare_density,
    compare_fields,
    deviation_summary,
    single_deviation,
)
from thermodensity.core.schemas import DensityField, SimulationRequest


def test_difference_formulas_and_per_formula_masks():
    a = [[4, 0, 5, np.nan, -1, 0, 1e308]]
    b = [[2, 4, 0, 5, 2, 0, 1e-308]]
    result = compare_density(a, b)
    absolute, relative, log_ratio = result
    np.testing.assert_allclose(absolute.values, [[2, -4, 5, np.nan, np.nan, 0, 1e308]])
    np.testing.assert_allclose(
        relative.values, [[100, -100, np.nan, np.nan, np.nan, np.nan, np.nan]]
    )
    np.testing.assert_allclose(
        log_ratio.values, [[np.log10(2), np.nan, np.nan, np.nan, np.nan, np.nan, 616]]
    )
    assert absolute.unit == "kg m-3"
    assert relative.unit == "%"
    assert log_ratio.unit == "1"
    assert absolute.invalid == {"nonfinite_density": 1, "negative_density": 1}
    assert relative.invalid == {**absolute.invalid, "zero_denominator": 2, "nonfinite_result": 1}
    assert log_ratio.invalid == {**absolute.invalid, "zero_denominator": 2, "zero_numerator": 1}


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"longitude": [[8, 2]]}, "longitude"),
        ({"latitude": [[-2], [2]]}, "latitude"),
        ({"altitude_km": 401}, "altitude"),
        ({"time": "2025-01-01T12:01:00Z"}, "UTC"),
        ({"latitude": [0], "longitude": [0]}, "shape"),
    ],
)
def test_comparison_rejects_misaligned_fields(change, expected):
    parameters = dict(
        model="test",
        time="2025-01-01T12:00:00Z",
        altitude_km=400,
        latitude=[[2], [-2]],
        longitude=[[2, 8]],
    )
    a = SimulationRequest(**parameters)
    b = SimulationRequest(**(parameters | change))
    with pytest.raises(ValueError, match=expected):
        compare_fields(
            DensityField(a, "1", np.ones(a.shape)), DensityField(b, "1", np.ones(b.shape))
        )


def test_deviation_summary_uses_the_reference_as_denominator():
    reference = [[2.0, 4.0, 0.0, -1.0, np.nan, 1.0]]
    candidate = [[4.0, 1.0, 5.0, 2.0, 2.0, np.inf]]
    summary = deviation_summary(reference, candidate)

    assert summary.total_points == 6
    assert summary.absolute_points == 3
    assert summary.relative_points == 2
    assert summary.excluded == {
        "nonfinite_density": 2,
        "negative_density": 1,
        "zero_reference": 1,
    }
    absolute = summary.absolute
    # candidate - reference: +2, -3, +5. A zero reference keeps the absolute
    # pair but cannot produce a percentage.
    assert absolute.mean == pytest.approx(4 / 3)
    assert absolute.mean_absolute == pytest.approx(10 / 3)
    assert absolute.rms == pytest.approx(np.sqrt(38 / 3))
    assert absolute.median_absolute == pytest.approx(3)
    assert absolute.maximum_absolute == pytest.approx(5)
    relative = summary.relative_percent
    # 100 * 2 / 2 = 100 %, 100 * -3 / 4 = -75 %.
    assert relative.mean == pytest.approx(12.5)
    assert relative.mean_absolute == pytest.approx(87.5)
    assert relative.rms == pytest.approx(np.sqrt(7812.5))
    assert relative.median_absolute == pytest.approx(87.5)
    assert relative.maximum_absolute == pytest.approx(100)


def test_deviation_summary_leaves_metrics_empty_without_valid_pairs():
    summary = deviation_summary([np.nan, 0.0, -2.0], [1.0, -1.0, 3.0])
    assert summary.absolute_points == 0
    assert summary.relative_points == 0
    assert summary.excluded == {"nonfinite_density": 1, "negative_density": 2}
    for metrics in (summary.absolute, summary.relative_percent):
        assert metrics.mean is None
        assert metrics.mean_absolute is None
        assert metrics.rms is None
        assert metrics.median_absolute is None
        assert metrics.maximum_absolute is None


def test_deviation_summary_handles_empty_and_overflowing_ratios():
    empty = deviation_summary([], [])
    assert empty.total_points == 0
    assert empty.excluded == {}
    assert empty.absolute.mean is None

    summary = deviation_summary([1e-308, 0.0], [1e308, 0.0])
    assert summary.absolute_points == 2
    assert summary.relative_points == 0
    assert summary.excluded == {"zero_reference": 1, "nonfinite_relative": 1}
    assert summary.absolute.maximum_absolute == pytest.approx(1e308)
    assert summary.relative_percent.mean is None


def test_deviation_summary_keeps_large_means_finite():
    summary = deviation_summary([0.0, 0.0], [1e308, 1e308])
    assert summary.absolute.mean == pytest.approx(1e308)
    assert summary.absolute.rms == pytest.approx(1e308)
    assert summary.absolute.median_absolute == pytest.approx(1e308)
    assert summary.relative_points == 0


def test_deviation_summary_reuses_the_difference_masks_and_direction():
    rng = np.random.default_rng(7)
    reference = rng.uniform(1e-13, 1e-11, size=200)
    candidate = rng.uniform(1e-13, 1e-11, size=200)
    reference[:5] = np.nan
    reference[5:8] = 0.0
    candidate[8:10] = -1.0
    absolute, relative, _log_ratio = compare_density(candidate, reference)
    summary = deviation_summary(reference, candidate)

    assert summary.total_points == 200
    assert summary.absolute_points == int(np.count_nonzero(np.isfinite(absolute.values)))
    assert summary.relative_points == int(np.count_nonzero(np.isfinite(relative.values)))
    assert summary.absolute.mean == pytest.approx(
        np.mean(absolute.values[np.isfinite(absolute.values)])
    )
    assert summary.relative_percent.mean == pytest.approx(
        np.mean(relative.values[np.isfinite(relative.values)])
    )
    assert summary.excluded == {
        "nonfinite_density": 5,
        "negative_density": 2,
        "zero_reference": 3,
    }


def test_deviation_summary_requires_matching_shapes():
    with pytest.raises(ValueError, match="shape"):
        deviation_summary([1.0, 2.0], [[1.0, 2.0]])


@pytest.mark.parametrize(
    ("reference", "candidate", "expected"),
    [
        (2.0, 4.0, (2.0, 100.0)),
        (2.0, 2.0, (0.0, 0.0)),
        (0.0, 5.0, (5.0, None)),
        (-1.0, 2.0, (None, None)),
        (2.0, -1.0, (None, None)),
        (np.nan, 1.0, (None, None)),
        (1.0, np.inf, (None, None)),
        (1e-308, 1e308, (1e308, None)),
    ],
)
def test_single_deviation_matches_the_field_masks(reference, candidate, expected):
    absolute, relative = single_deviation(reference, candidate)
    assert absolute == (pytest.approx(expected[0]) if expected[0] is not None else None)
    assert relative == (pytest.approx(expected[1]) if expected[1] is not None else None)
