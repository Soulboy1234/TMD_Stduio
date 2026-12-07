from dataclasses import replace
from datetime import timedelta

import numpy as np
import pytest

from thermodensity.core.grid import GlobalGrid
from thermodensity.core.schemas import DensityField
from thermodensity.core.section import SectionTimeSeriesRequest
from thermodensity.visualization.density_section import (
    DIVERGING_COLORMAP,
    draw_section,
    draw_section_difference,
)


def has_cjk(text: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in text)


def request(**changes):
    values = {
        "model": "first",
        "start": "2025-01-01T00:00:00Z",
        "end": "2025-01-01T03:00:00Z",
        "step": timedelta(hours=1),
        "altitude_km": 400,
        "axis": "latitude",
        "fixed": 121.4737,
        "resolution_deg": 5,
        "driver_mode": "manual",
    }
    return SectionTimeSeriesRequest(**(values | changes))


def field(section: SectionTimeSeriesRequest, name: str, factor: float = 1.0) -> DensityField:
    sampling = section.sampling_request()
    values = 1e-12 * (1 + 0.1 * np.cos(np.deg2rad(sampling.latitude_deg)))
    return DensityField(
        sampling,
        "1",
        values * factor,
        calculation_metadata={"model_name": name},
    )


def test_latitude_section_builds_time_by_latitude():
    section = request()
    sampling = section.sampling_request()

    assert section.sample_count == 4 * 37
    assert sampling.shape == (4, 37)
    np.testing.assert_array_equal(
        sampling.latitude_deg, np.broadcast_to(GlobalGrid(5).latitude, (4, 37))
    )
    np.testing.assert_array_equal(sampling.longitude_deg, np.full((4, 37), 121.4737))
    assert sampling.time_utc[0, 0].isoformat() == "2025-01-01T00:00:00+00:00"
    assert sampling.time_utc[-1, 0].isoformat() == "2025-01-01T03:00:00+00:00"
    assert not sampling.time_utc.flags.writeable


def test_longitude_section_builds_time_by_longitude():
    section = request(axis="longitude", fixed=31.2304, resolution_deg=2)
    sampling = section.sampling_request()

    assert section.sample_count == 4 * 180
    assert sampling.shape == (4, 180)
    np.testing.assert_array_equal(
        sampling.longitude_deg, np.broadcast_to(GlobalGrid(2).longitude, (4, 180))
    )
    np.testing.assert_array_equal(sampling.latitude_deg, np.full((4, 180), 31.2304))


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"axis": "height"}, "剖面方向"),
        ({"fixed": 200}, "固定经度"),
        ({"axis": "longitude", "fixed": 95}, "固定纬度"),
        ({"resolution_deg": 3}, "分辨率"),
        ({"resolution_deg": True}, "分辨率"),
        ({"end": "2024-12-31T23:00:00Z"}, "结束时间"),
        ({"step": timedelta(0)}, "步长"),
        ({"end": "2025-01-01T03:30:00Z"}, "整除"),
        ({"end": "2026-03-01T00:00:00Z"}, "10,000"),
        ({"end": "2025-02-20T00:00:00Z", "resolution_deg": 1}, "200,000"),
    ],
)
def test_section_rejects_ambiguous_or_unbounded_sampling(changes, message):
    with pytest.raises(ValueError, match=message):
        request(**changes)


def test_section_figure_shares_utc_axis_and_density_scale():
    first_request = request()
    first = field(first_request, "First")
    second = field(replace(first_request, model="second"), "Second", factor=2.0)

    figure = draw_section([first, second], axis="latitude")
    panels = figure.axes[:2]

    assert [panel.get_title() for panel in panels] == [
        "First · latitude–time section",
        "Second · latitude–time section",
    ]
    assert panels[0].get_xlabel() == "UTC"
    assert panels[0].get_ylabel() == "Geographic latitude [°]"
    assert panels[0].collections[0].norm.vmin == panels[1].collections[0].norm.vmin
    assert panels[0].collections[0].norm.vmax == panels[1].collections[0].norm.vmax
    assert figure.axes[-1].get_xlabel() == "log₁₀(ρ / kg m⁻³)"
    assert "121.4737° longitude" in figure.get_suptitle()


def test_longitude_section_figure_uses_linear_density_label():
    section = request(axis="longitude", fixed=31.2304)
    figure = draw_section([field(section, "First")], axis="longitude", scale="linear")
    panel = figure.axes[0]

    assert panel.get_ylabel() == "Geographic longitude [°]"
    assert figure.axes[-1].get_xlabel() == "Mass density [kg m⁻³]"
    assert "31.2304° latitude" in figure.get_suptitle()


def test_single_panel_section_wraps_the_suptitle():
    section = request()

    title = draw_section([field(section, "First")], axis="latitude").get_suptitle()

    assert title.splitlines() == [
        "2025-01-01 00:00 → 2025-01-01 03:00 UTC",
        "121.4737° longitude, 400 km geometric altitude",
    ]


def test_section_figure_rejects_misaligned_sections():
    first_request = request()
    second_request = request(fixed=120)
    fields = [field(first_request, "First"), field(second_request, "Second")]

    with pytest.raises(ValueError, match="same UTC axis"):
        draw_section(fields, axis="latitude")


def test_section_figure_rejects_the_other_axis():
    section = request()

    with pytest.raises(ValueError, match="same UTC axis"):
        draw_section([field(section, "First")], axis="longitude")


def figure_texts(figure) -> list[str]:
    """Every string drawn inside the figure, titles and colour-bar labels included."""
    return [text.get_text() for text in figure.findobj(lambda item: hasattr(item, "get_text"))]


def test_section_difference_figure_is_symmetric_and_labeled_in_ascii():
    first = field(request(), "First")
    second = field(request(model="second"), "Second", factor=2.0)
    difference = np.asarray(first.density_kg_m3) - np.asarray(second.density_kg_m3)

    figure = draw_section_difference(
        [first, second], [difference, difference], axis="latitude", label="Δρ = A − B [kg m⁻³]"
    )
    panels = figure.axes[:2]

    assert [panel.get_title() for panel in panels] == [
        "First · difference latitude–time section",
        "Second · difference latitude–time section",
    ]
    assert panels[0].get_ylabel() == "Geographic latitude [°]"
    # 有正有负：对称范围必须让 0 落在中间，否则符号被色标强调得不一致。
    norm = panels[0].collections[0].norm
    assert norm.vmin == -norm.vmax and norm.vmax > 0
    assert panels[0].collections[0].cmap.name == DIVERGING_COLORMAP
    assert figure.axes[-1].get_xlabel() == "Δρ = A − B [kg m⁻³]"
    # 图内文字只用可渲染字符：默认字体没有中文字形。
    assert not any(has_cjk(text) for text in figure_texts(figure))


def test_section_difference_panel_titles_name_the_explicit_pair():
    """A/B 单对差值只画一栏，标题写明是哪两个模型，且不含中文字形。"""
    first = field(request(), "First")
    second = field(request(model="second"), "Second", factor=1.5)
    difference = np.asarray(first.density_kg_m3) - np.asarray(second.density_kg_m3)

    figure = draw_section_difference(
        [second],
        [difference],
        axis="latitude",
        label="100 × (A − B) / B [%]",
        titles=["Second − First · difference latitude–time section"],
    )

    assert figure.axes[0].get_title() == "Second − First · difference latitude–time section"
    assert figure.axes[-1].get_xlabel() == "100 × (A − B) / B [%]"
    assert not any(has_cjk(text) for text in figure_texts(figure))

    with pytest.raises(ValueError, match="one title per panel"):
        draw_section_difference(
            [first], [difference], axis="latitude", label="%", titles=["a", "b"]
        )


def test_section_difference_figure_rejects_mismatched_models():
    first = field(request(), "First")
    difference = np.zeros_like(np.asarray(first.density_kg_m3))

    with pytest.raises(ValueError, match="one field and one panel per model"):
        draw_section_difference([first], [difference, difference], axis="latitude", label="Δρ")
