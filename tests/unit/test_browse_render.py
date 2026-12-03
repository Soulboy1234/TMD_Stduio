"""Unit coverage for the browse figure: every parameter gets its own row."""

from datetime import UTC, datetime, timedelta

import pandas as pd

from thermodensity.services.desktop_data import BrowseResult, Series
from thermodensity.web.render import browse_figure, browse_view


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
        )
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
    single = browse_figure(_result(_series("Dst", "nT", "kyoto/hour_dst", (-1.0,))))
    many = browse_figure(
        _result(*(_series(name, "nT", f"kyoto/{name}", (1.0,)) for name in ("AE", "Dst", "SYM-H")))
    )

    assert len(single.axes) == 1
    assert len(many.axes) == 3
    assert many.get_figheight() > single.get_figheight()


def test_no_records_returns_no_image() -> None:
    view = browse_view(BrowseResult(pd.DataFrame(), (), 0))

    assert view["image"] is None
    assert view["width"] == 0 and view["height"] == 0
