"""Unit coverage for the browse figure: every parameter gets its own row."""

from datetime import UTC, datetime, timedelta

import matplotlib.dates as mdates
import numpy as np
import pandas as pd
import pytest

from thermodensity.data.types import TimeWindow
from thermodensity.services.desktop_data import (
    BrowseResult,
    Series,
    nearest_observation,
)
from thermodensity.web.render import browse_figure, browse_view

WINDOW = TimeWindow(datetime(2026, 11, 1, tzinfo=UTC), datetime(2026, 11, 4, tzinfo=UTC))
LONG_WINDOW = TimeWindow(datetime(2024, 12, 1, tzinfo=UTC), datetime(2025, 2, 1, tzinfo=UTC))


def _series(parameter: str, unit: str, label: str, values: tuple[float, ...]) -> Series:
    start = datetime(2026, 11, 1, tzinfo=UTC)
    times = tuple(start + timedelta(hours=index) for index in range(len(values)))
    return Series(parameter=parameter, unit=unit, label=label, times=times, values=values)


def _result(*series: Series) -> BrowseResult:
    return BrowseResult(pd.DataFrame(), series, sum(len(item.values) for item in series))


def test_each_parameter_gets_its_own_row_with_its_unit_and_legend() -> None:
    figure = browse_figure(
        _result(
            _series("Dst", "nT", "kyoto/hour_dst · 3600 s", (-10.0, -12.0)),
            _series("Kp", "index", "gfz/Kp · 10800 s", (2.0, 3.0)),
            _series("Dst", "nT", "omni/OMNI2_H0_MRG1HR · 3600 s", (-9.0, -11.0)),
        ),
        WINDOW,
    )

    assert len(figure.axes) == 2
    assert [axis.get_title(loc="left") for axis in figure.axes] == ["Dst", "Kp"]
    assert [axis.get_ylabel() for axis in figure.axes] == ["nT", "index"]
    legend = figure.axes[0].get_legend()
    assert [text.get_text() for text in legend.get_texts()] == [
        "kyoto/hour_dst · 3600 s",
        "omni/OMNI2_H0_MRG1HR · 3600 s",
    ]


def test_rows_grow_with_the_number_of_parameters() -> None:
    single = browse_figure(_result(_series("Dst", "nT", "kyoto/hour_dst", (-1.0,))), WINDOW)
    many = browse_figure(
        _result(*(_series(name, "nT", f"kyoto/{name}", (1.0,)) for name in ("AE", "Dst", "SYM-H"))),
        WINDOW,
    )

    assert len(single.axes) == 1
    assert len(many.axes) == 3
    assert many.get_figheight() > single.get_figheight()


def test_every_row_spans_the_requested_window_with_shared_ticks() -> None:
    """Rows must not stop at their last sample and must share one time axis."""
    figure = browse_figure(
        _result(
            _series("Dst", "nT", "kyoto/hour_dst", (-10.0, -12.0)),
            _series("Kp", "index", "gfz/Kp", (2.0,)),
        ),
        WINDOW,
    )

    expected = pytest.approx((mdates.date2num(WINDOW.start), mdates.date2num(WINDOW.end)))
    for axis in figure.axes:
        assert axis.get_xlim() == expected
    ticks = [axis.get_xticks() for axis in figure.axes]
    assert all(np.array_equal(ticks[0], other) for other in ticks[1:])
    assert len(ticks[0]) > 1


def test_ticks_stay_uniform_across_months_and_years() -> None:
    """A two-month axis must not jump from Dec 22 straight to Jan 1."""
    figure = browse_figure(
        _result(_series("AE", "nT", "kyoto/min_ae · 60 s", (1.0, 2.0, 3.0))), LONG_WINDOW
    )
    axis = figure.axes[0]

    ticks = axis.get_xticks()
    gaps = np.diff(ticks)
    assert len(ticks) >= 8
    assert np.allclose(gaps, gaps[0])
    labels = [text.get_text() for text in axis.get_xticklabels()]
    assert all("\n" in label for label in labels)
    # Dec 29 must be present: the old locator skipped it and left a ten-day gap.
    december = [mdates.num2date(value, tz=UTC) for value in ticks]
    assert any(moment.month == 12 and moment.day == 29 for moment in december)


def test_figure_names_utc_instead_of_a_bare_caption() -> None:
    figure = browse_figure(_result(_series("Dst", "nT", "kyoto/hour_dst", (1.0,))), WINDOW)
    captions = [text.get_text() for text in figure.texts]

    assert any("UTC" in caption for caption in captions)
    assert all(caption != "UTC" for caption in captions)


def test_view_reports_plot_boxes_for_hover() -> None:
    result = _result(
        _series("Dst", "nT", "kyoto/hour_dst", (-10.0, -12.0)),
        _series("Kp", "index", "gfz/Kp", (2.0, 3.0)),
    )
    view = browse_view(result, WINDOW)

    boxes = view["axes"]
    assert [box["parameter"] for box in boxes] == ["Dst", "Kp"]
    for box in boxes:
        x, y, width, height = box["bbox"]
        assert 0 <= x < view["width"]
        assert 0 <= y < view["height"]
        assert x + width <= view["width"] + 0.5
        assert y + height <= view["height"] + 0.5
    assert boxes[0]["bbox"][1] < boxes[1]["bbox"][1]


def test_nearest_observation_skips_gap_markers_and_distant_samples() -> None:
    start = datetime(2026, 11, 1, tzinfo=UTC)
    times = tuple(start + timedelta(minutes=index) for index in range(3))
    series = Series("Dst", "nT", "kyoto/hour_dst", times, (-1.0, float("nan"), -3.0), 60)

    found = nearest_observation(series, start + timedelta(minutes=1, seconds=30))
    assert found == (times[2], -3.0)
    assert nearest_observation(series, start + timedelta(minutes=10)) is None


def test_no_records_returns_no_image() -> None:
    view = browse_view(BrowseResult(pd.DataFrame(), (), 0), WINDOW)

    assert view["image"] is None
    assert view["width"] == 0 and view["height"] == 0
    assert view["axes"] == []
