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


def test_long_same_model_formula_fits_section_png(monkeypatch):
    """Synthetic arrays only. Check the text bounds at the actual PNG resolution."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    from thermodensity.compute.comparison import compare_perturbations
    from thermodensity.web import render

    first = field(request(), "TMD_ResNetModel")
    second = field(request(), "TMD_ResNetModel", factor=1.5)
    relative = compare_perturbations(first.density_kg_m3, second.density_kg_m3)[1]
    save = render.png_data_url

    def inspect(figure):
        figure.set_dpi(render.PNG_DPI)
        FigureCanvasAgg(figure).draw()
        title = figure.axes[0].title
        assert title.get_text().replace("\n", " ") == (
            "100 × (Δρ(TMD_ResNetModel (A)) − Δρ(TMD_ResNetModel (B))) / |Δρ(TMD_ResNetModel (B))|"
        )
        box = title.get_window_extent()
        assert 0 <= box.x0 < box.x1 <= figure.bbox.width
        assert 0 <= box.y0 < box.y1 <= figure.bbox.height
        return save(figure)

    monkeypatch.setattr(render, "png_data_url", inspect)
    render.section_perturbation_difference_view(
        first, second, relative, axis="latitude", key="relative", label_a="one", label_b="two"
    )


def test_section_difference_figure_rejects_mismatched_models():
    first = field(request(), "First")
    difference = np.zeros_like(np.asarray(first.density_kg_m3))

    with pytest.raises(ValueError, match="one field and one panel per model"):
        draw_section_difference([first], [difference, difference], axis="latitude", label="Δρ")


def test_section_and_series_axes_do_not_mix():
    from thermodensity.core.schemas import SimulationRequest
    from thermodensity.visualization.density_section import _time_edges
    from thermodensity.visualization.density_time_series import (
        draw_series_comparison,
        draw_time_series,
    )
    from thermodensity.visualization.perturbation import draw_perturbation, draw_perturbation_deltas

    panel = field(request(), "synthetic")
    stamp = panel.time_utc[0, 0]
    half = timedelta(minutes=30)
    assert _time_edges([stamp]) == [stamp - half, stamp + half]

    def series(model="first", latitude=0):
        sampling = SimulationRequest(
            model=model, time=[stamp], latitude=latitude, longitude=0, altitude_km=400
        )
        return DensityField(sampling, "1", np.array([1e-12]))

    current = series()
    for invalid, reason in (
        (panel, "shapes"),
        (series(latitude=1), "coordinates"),
        (series("other"), "same model"),
    ):
        with pytest.raises(ValueError, match=reason):
            draw_perturbation([current], [invalid])
    with pytest.raises(ValueError, match="quiet reference"):
        draw_perturbation([current], [])
    with pytest.raises(ValueError, match="one delta"):
        draw_perturbation_deltas([current], [])
    point = DensityField(
        SimulationRequest(model="first", time=stamp, latitude=0, longitude=0, altitude_km=400),
        "1",
        1e-12,
    )
    with pytest.raises(ValueError, match="series and UTC sections"):
        draw_perturbation_deltas([point], [np.asarray(0.0)])
    with pytest.raises(ValueError, match="At least"):
        draw_time_series([])
    with pytest.raises(ValueError, match="one-dimensional"):
        draw_time_series([panel])
    with pytest.raises(ValueError, match="scale"):
        draw_time_series([current], scale="invalid")
    with pytest.raises(ValueError, match="At least"):
        draw_series_comparison([], title="fixture")
    with pytest.raises(ValueError, match="scale"):
        draw_series_comparison([current], title="fixture", scale="invalid")
    with pytest.raises(ValueError, match="two-dimensional"):
        draw_section([current], axis="latitude")


def test_section_limits_and_inconsistent_panels():
    panel = field(request(), "synthetic")
    with pytest.raises(ValueError, match="At least"):
        draw_section([], axis="latitude")
    with pytest.raises(ValueError, match="axis"):
        draw_section([panel], axis="height")
    with pytest.raises(ValueError, match="scale"):
        draw_section([panel], axis="latitude", scale="sqrt")
    with pytest.raises(ValueError, match="title"):
        draw_section([panel], axis="latitude", titles=[])
    with pytest.raises(ValueError, match="at least"):
        draw_section_difference([], [], axis="latitude", label="empty")
    with pytest.raises(ValueError, match="axis"):
        draw_section_difference(
            [panel], [np.asarray(panel.density_kg_m3)], axis="height", label="invalid"
        )
    figure = draw_section([panel], axis="latitude", color_limits=(-15, -10))
    assert figure.axes[0].collections[0].get_clim() == (-15, -10)
