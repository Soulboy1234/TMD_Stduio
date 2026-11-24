from dataclasses import replace
from datetime import timedelta

import numpy as np
import pytest

from thermodensity.core.schemas import DensityField
from thermodensity.core.time_series import PointTimeSeriesRequest
from thermodensity.visualization.density_time_series import draw_time_series


def request(**changes):
    values = {
        "model": "first",
        "start": "2025-01-01T00:00:00Z",
        "end": "2025-01-01T03:00:00Z",
        "step": timedelta(hours=1),
        "altitude_km": 400,
        "latitude": 31.2304,
        "longitude": 121.4737,
        "driver_mode": "manual",
    }
    return PointTimeSeriesRequest(**(values | changes))


def test_point_time_series_builds_inclusive_read_only_utc_sampling():
    series = request()
    sampling = series.sampling_request()

    assert series.sample_count == 4
    assert sampling.shape == (4,)
    assert sampling.time_utc[0].isoformat() == "2025-01-01T00:00:00+00:00"
    assert sampling.time_utc[-1].isoformat() == "2025-01-01T03:00:00+00:00"
    np.testing.assert_array_equal(sampling.altitude_km, [400] * 4)
    np.testing.assert_array_equal(sampling.latitude_deg, [31.2304] * 4)
    np.testing.assert_array_equal(sampling.longitude_deg, [121.4737] * 4)
    assert not sampling.time_utc.flags.writeable


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"end": "2024-12-31T23:00:00Z"}, "结束时间"),
        ({"step": timedelta(0)}, "步长"),
        ({"end": "2025-01-01T03:30:00Z"}, "整除"),
        ({"end": "2026-03-01T00:00:00Z"}, "10,000"),
    ],
)
def test_point_time_series_rejects_ambiguous_or_unbounded_sampling(changes, message):
    with pytest.raises(ValueError, match=message):
        request(**changes)


def test_time_series_figure_uses_shared_utc_axis_and_density_units():
    first_request = request()
    first = DensityField(
        first_request.sampling_request(),
        "1",
        np.array([1.0e-12, 1.1e-12, 1.2e-12, 1.3e-12]),
        calculation_metadata={"model_name": "First"},
    )
    second_request = replace(first_request, model="second")
    second = DensityField(
        second_request.sampling_request(),
        "1",
        np.array([2.0e-12, 2.1e-12, 2.2e-12, 2.3e-12]),
        calculation_metadata={"model_name": "Second"},
    )

    figure = draw_time_series([first, second])
    axis = figure.axes[0]

    assert [line.get_label() for line in axis.lines] == ["First", "Second"]
    np.testing.assert_array_equal(axis.lines[0].get_ydata(), first.density_kg_m3)
    assert axis.get_xlabel() == "UTC"
    assert axis.get_ylabel() == "Mass density [kg m⁻³]"
    assert axis.get_yscale() == "log"
    assert "31.2304°" in axis.get_title()


def test_time_series_figure_rejects_misaligned_samples():
    first_request = request()
    second_request = request(model="second", longitude=120)
    fields = [
        DensityField(first_request.sampling_request(), "1", np.full(4, 1e-12)),
        DensityField(second_request.sampling_request(), "1", np.full(4, 2e-12)),
    ]

    with pytest.raises(ValueError, match="same UTC samples and location"):
        draw_time_series(fields)
