import numpy as np
import pytest

from thermodensity.compute.comparison import compare_density, compare_fields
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
