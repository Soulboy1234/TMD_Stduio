"""Unit coverage for quiet-reference runs, perturbation math and curve payloads."""

from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
import pytest

from thermodensity.core.schemas import (
    DensityField,
    DriverMode,
    DriverProvenance,
    DriverTrace,
    ProvenanceStatus,
    QualityPolicy,
    SimulationRequest,
    SourceRecord,
)
from thermodensity.models.base import (
    DriverRequirement,
    ModelMetadata,
    ResolvedDrivers,
    driver_traces,
)
from thermodensity.models.drivers.manual import ManualDriverProvider
from thermodensity.services.perturbation_service import (
    ReferenceInput,
    manual_values,
    perturbation_delta,
    perturbation_stats,
    quiet_request,
    reference_inputs,
    resolve_inputs,
    run_reference,
)
from thermodensity.visualization.perturbation import draw_perturbation
from thermodensity.web.perturbation import compress_curve, curve_payload, decimate

START = datetime(2025, 1, 1, 0, tzinfo=UTC)
TIMES = np.array([START + timedelta(hours=index) for index in range(4)], dtype=object)
SOURCE = SourceRecord("fixture", "demo")


def _metadata(*, dtc: bool = False) -> ModelMetadata:
    optional = (
        DriverRequirement(
            "ap_history",
            "index",
            "current and previous 3 h bins",
            lambda stamp: tuple(stamp - timedelta(hours=3 * index) for index in range(2)),
            0,
            400,
            width=3,
            tag_count=2,
            quiet_reference_from="Ap",
        ),
    )
    if dtc:
        optional = (
            *optional,
            DriverRequirement(
                "dTc",
                "K",
                "storm temperature correction",
                lambda stamp: (stamp,),
                0,
                2000,
            ),
        )
    return ModelMetadata(
        "demo",
        "Demo",
        "1",
        None,
        "fixture",
        "fixture",
        (0, 1000),
        (
            DriverRequirement("flux", "sfu", "fixture flux", lambda stamp: (stamp,), 1, 500),
            DriverRequirement("Ap", "index", "fixture daily Ap", lambda stamp: (stamp,), 0, 400),
        ),
        frozenset(DriverMode),
        optional_drivers=optional,
    )


def _request() -> SimulationRequest:
    return SimulationRequest(
        model="demo",
        time=TIMES,
        altitude_km=400.0,
        latitude=10.0,
        longitude=20.0,
    )


def _drivers(request: SimulationRequest, metadata: ModelMetadata) -> ResolvedDrivers:
    size = int(np.prod(request.shape))
    flux = (np.arange(size, dtype=float) * 10 + 10).reshape(request.shape)
    ap = (np.arange(size, dtype=float) * 2 + 4).reshape(request.shape)
    history = np.arange(size * 3, dtype=float).reshape(request.shape + (3,))
    return ResolvedDrivers(
        {"flux": flux, "Ap": ap, "ap_history": history},
        DriverMode.AUTOMATIC,
        "fixture",
        (
            DriverProvenance(
                "flux",
                "sfu",
                metadata.required_drivers[0].expected_tags(request),
                (SOURCE,),
            ),
            DriverProvenance(
                "Ap",
                "index",
                metadata.required_drivers[1].expected_tags(request),
                (SOURCE,),
            ),
            DriverProvenance(
                "ap_history",
                "index",
                metadata.optional_drivers[0].expected_tags(request),
                (SOURCE,),
            ),
        ),
        ProvenanceStatus.PARTIAL,
    )


def _field(
    request: SimulationRequest, drivers: ResolvedDrivers, density: Any = None
) -> DensityField:
    values = np.full(request.shape, 1e-12) if density is None else density
    return DensityField(
        request,
        "1",
        values,
        driver_metadata=drivers.provenance,
        calculation_metadata={"model_name": "Demo"},
    )


def test_driver_traces_follow_the_time_axis() -> None:
    request = _request()
    metadata = _metadata()
    drivers = _drivers(request, metadata)
    traces = driver_traces("demo", request, drivers)
    assert [trace.parameter for trace in traces] == ["flux", "Ap", "ap_history"]
    assert traces[0].values.shape == (4,)
    assert traces[1].values.shape == (4,)
    assert traces[2].values.shape == (4, 3)
    assert traces[0].times.tolist() == TIMES.tolist()
    assert traces[0].unit == "sfu"


def test_driver_traces_collapse_section_axis() -> None:
    times = np.array([START + timedelta(hours=index) for index in range(2)], dtype=object)[:, None]
    request = SimulationRequest(
        model="demo",
        time=times,
        altitude_km=400.0,
        latitude=np.array([[0.0, 30.0]]),
        longitude=np.array([[120.0, 120.0]]),
    )
    metadata = _metadata()
    drivers = _drivers(request, metadata)
    traces = driver_traces("demo", request, drivers)
    assert traces[0].values.shape == (2,)
    assert traces[2].values.shape == (2, 3)


def test_reference_inputs_default_to_window_medians() -> None:
    request = _request()
    metadata = _metadata()
    drivers = _drivers(request, metadata)
    field = _field(request, drivers)
    inputs = reference_inputs(field, driver_traces("demo", request, drivers), metadata)
    assert [item.name for item in inputs] == ["flux", "Ap", "ap_history"]
    assert inputs[0].value == pytest.approx(25.0)
    assert inputs[0].minimum == 1 and inputs[0].maximum == 500
    assert inputs[1].value == pytest.approx(7.0)
    assert inputs[1].derived_from is None
    # 3 h 历史不再取自身中位数（5.5），而是取日 Ap 常数，表示稳定的平均活动水平。
    assert inputs[2].value == pytest.approx(7.0)
    assert inputs[2].width == 3
    assert inputs[2].derived_from == "Ap"


def test_reference_inputs_zero_the_storm_correction() -> None:
    metadata = _metadata(dtc=True)
    request = _request()
    size = int(np.prod(request.shape))
    drivers = ResolvedDrivers(
        {
            "flux": (np.arange(size, dtype=float) * 10 + 10).reshape(request.shape),
            "Ap": np.full(request.shape, 9.0),
            "ap_history": np.arange(size * 3, dtype=float).reshape(request.shape + (3,)),
            "dTc": np.full(request.shape, 55.0),
        },
        DriverMode.AUTOMATIC,
        "fixture",
        (
            DriverProvenance(
                "flux", "sfu", metadata.required_drivers[0].expected_tags(request), (SOURCE,)
            ),
            DriverProvenance(
                "Ap", "index", metadata.required_drivers[1].expected_tags(request), (SOURCE,)
            ),
            DriverProvenance(
                "ap_history",
                "index",
                metadata.optional_drivers[0].expected_tags(request),
                (SOURCE,),
            ),
            DriverProvenance(
                "dTc", "K", metadata.optional_drivers[1].expected_tags(request), (SOURCE,)
            ),
        ),
        ProvenanceStatus.PARTIAL,
    )
    field = _field(request, drivers)
    inputs = reference_inputs(field, driver_traces("demo", request, drivers), metadata)
    assert inputs[-1].name == "dTc" and inputs[-1].value == 0.0


def test_quiet_request_keeps_coordinates_and_drops_interpolation() -> None:
    request = SimulationRequest(
        model="demo",
        time=TIMES,
        altitude_km=400.0,
        latitude=10.0,
        longitude=20.0,
        driver_mode=DriverMode.DATABASE,
        quality_policy=QualityPolicy(allow_unknown=False),
        model_options={"geomagnetic_activity": "storm_interp"},
    )
    quiet = quiet_request(request)
    assert quiet.driver_mode == DriverMode.MANUAL
    assert quiet.driver_interpolation.value == "step"
    assert quiet.synchronize is False
    assert quiet.model_options["geomagnetic_activity"] == "storm"
    assert quiet.quality_policy.allow_unknown is False
    assert np.array_equal(quiet.time_utc, request.time_utc)
    assert np.array_equal(quiet.latitude_deg, request.latitude_deg)


def test_manual_values_fill_constants_on_model_tags() -> None:
    metadata = _metadata()
    request = quiet_request(_request())
    inputs = reference_inputs(_field(_request(), _drivers(_request(), metadata)), (), metadata)
    # 3 h ap 历史不再提交：只填两个独立输入，派生值自动跟随日 Ap。
    resolved_inputs = resolve_inputs(inputs, {"flux": 12, "Ap": 7})
    assert [item.value for item in resolved_inputs] == [12.0, 7.0, 7.0]
    supplied = manual_values(request, metadata, resolved_inputs)
    assert supplied["flux"].values.tolist() == [12.0] * 4
    assert supplied["ap_history"].values.shape == (4, 3)
    assert np.all(supplied["ap_history"].values == 7)
    assert supplied["ap_history"].source.source_version == "manual constant from Ap"
    resolved = ManualDriverProvider().resolve(request, metadata, supplied)
    assert resolved.values["flux"].shape == (4,)
    assert resolved.mode == DriverMode.MANUAL
    assert resolved.provenance[0].sources[0].product_id == "quiet-reference"


def test_resolve_inputs_copy_the_source_value_into_derived_inputs() -> None:
    request = _request()
    metadata = _metadata()
    drivers = _drivers(request, metadata)
    inputs = reference_inputs(
        _field(request, drivers), driver_traces("demo", request, drivers), metadata
    )
    resolved = {item.name: item for item in resolve_inputs(inputs, {"flux": 10, "Ap": 33})}
    assert resolved["ap_history"].derived_from == "Ap"
    assert resolved["ap_history"].value == pytest.approx(33.0)
    # 旧客户端回传与派生值相同的默认值仍可接受，不会中断计算。
    assert resolve_inputs(inputs, {"flux": 10, "Ap": 33, "ap_history": 33})


def test_derived_inputs_stay_independent_without_their_source() -> None:
    request = _request()
    metadata = _metadata()
    full = _drivers(request, metadata)
    drivers = ResolvedDrivers(
        {name: value for name, value in full.values.items() if name != "Ap"},
        DriverMode.AUTOMATIC,
        "fixture",
        tuple(item for item in full.provenance if item.parameter != "Ap"),
        ProvenanceStatus.PARTIAL,
    )
    inputs = reference_inputs(
        _field(request, drivers), driver_traces("demo", request, drivers), metadata
    )
    history = next(item for item in inputs if item.name == "ap_history")
    assert history.derived_from is None
    assert history.value == pytest.approx(5.5)


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"Ap": 7}, "缺少参考值"),
        ({"flux": "abc", "Ap": 7}, "不是数字"),
        ({"flux": 900, "Ap": 7}, "参考值需在"),
        ({"flux": float("nan"), "Ap": 7}, "有限数值"),
        ({"flux": 10, "Ap": 7, "ap_history": 3}, "不接受单独指定"),
    ],
)
def test_resolve_inputs_reject_bad_constants(values: dict[str, Any], message: str) -> None:
    metadata = _metadata()
    inputs = reference_inputs(_field(_request(), _drivers(_request(), metadata)), (), metadata)
    with pytest.raises(ValueError, match=message):
        resolve_inputs(inputs, values)


def test_resolve_inputs_require_integer_dtc() -> None:
    inputs = (ReferenceInput("dTc", "K", "correction", 0, 2000, 1, 0.0),)
    with pytest.raises(ValueError, match="整数"):
        resolve_inputs(inputs, {"dTc": 1.5})


def test_perturbation_delta_and_stats() -> None:
    request = _request()
    metadata = _metadata()
    drivers = _drivers(request, metadata)
    current = _field(request, drivers, np.array([1.0e-12, 2.0e-12, 3.0e-12, 4.0e-12]))
    reference = _field(request, drivers, np.array([0.5e-12, 1.0e-12, 3.5e-12, 2.0e-12]))
    delta = perturbation_delta(current, reference)
    assert delta.tolist() == pytest.approx([0.5e-12, 1.0e-12, -0.5e-12, 2.0e-12])
    stats = perturbation_stats(delta)
    assert stats.minimum == pytest.approx(-0.5e-12)
    assert stats.maximum == pytest.approx(2.0e-12)
    assert stats.mean == pytest.approx(0.75e-12)
    assert stats.median == pytest.approx(0.75e-12)
    assert stats.rms == pytest.approx(np.sqrt((0.25 + 1 + 0.25 + 4) / 4) * 1e-12)


def test_perturbation_delta_rejects_a_different_time_axis() -> None:
    metadata = _metadata()
    request = _request()
    drivers = _drivers(request, metadata)
    shifted = SimulationRequest(
        model="demo",
        time=TIMES + timedelta(hours=1),
        altitude_km=400.0,
        latitude=10.0,
        longitude=20.0,
    )
    with pytest.raises(ValueError, match="同一 UTC 轴"):
        perturbation_delta(_field(request, drivers), _field(shifted, drivers))


def test_run_reference_uses_manual_constants() -> None:
    metadata = _metadata()
    request = _request()
    drivers = _drivers(request, metadata)
    field = _field(request, drivers, np.full(4, 3e-12))
    inputs = reference_inputs(field, driver_traces("demo", request, drivers), metadata)

    class Recorder:
        def __init__(self) -> None:
            self.request: SimulationRequest | None = None
            self.supplied: Any = None
            self.registry = self

        @staticmethod
        def get(_model: str) -> Any:
            class Adapter:
                @staticmethod
                def get_metadata() -> ModelMetadata:
                    return metadata

            return Adapter()

        def run_with_drivers(self, request: SimulationRequest, supplied: Any) -> Any:
            self.request = request
            self.supplied = supplied
            resolved = ManualDriverProvider().resolve(request, metadata, supplied)
            density = np.full(request.shape, 1e-12) + resolved.values["flux"] * 1e-16
            return _field(request, resolved, density), resolved

    recorder = Recorder()
    resolved = resolve_inputs(inputs, {"flux": 1, "Ap": 5})
    run = run_reference(recorder, field, resolved)  # type: ignore[arg-type]
    assert recorder.request is not None
    assert recorder.request.driver_mode == DriverMode.MANUAL
    assert np.all(run.field.density_kg_m3 == 1e-12 + 1e-16)
    assert run.inputs[0].name == "flux"
    assert run.inputs[0].value == 1.0


def test_compress_curve_keeps_plateau_edges() -> None:
    times = [START + timedelta(hours=index) for index in range(6)]
    kept_times, kept = compress_curve(times, [1.0, 1.0, 1.0, 2.0, 2.0, 2.0])
    assert kept == [1.0, 1.0, 2.0, 2.0]
    assert kept_times == [times[0], times[2], times[3], times[5]]


def test_compress_curve_keeps_every_change() -> None:
    times = [START + timedelta(hours=index) for index in range(4)]
    _, kept = compress_curve(times, [1.0, 2.0, 3.0, 4.0])
    assert kept == [1.0, 2.0, 3.0, 4.0]


def test_decimate_keeps_the_last_sample() -> None:
    times = [START + timedelta(hours=index) for index in range(11)]
    kept_times, kept, truncated = decimate(times, list(range(11)), 4)
    assert truncated is True
    assert kept_times[-1] == times[-1]
    assert kept[-1] == 10
    assert len(kept) <= 5


def test_curve_payload_reports_vector_width() -> None:
    request = _request()
    metadata = _metadata()
    traces = driver_traces("demo", request, _drivers(request, metadata))
    payload = curve_payload(traces[2])
    assert payload["name"] == "ap_history"
    assert payload["components"] == 3
    assert payload["values"] == [0.0, 3.0, 6.0, 9.0]
    assert payload["component_values"] == [
        [0.0, 3.0, 6.0, 9.0],
        [1.0, 4.0, 7.0, 10.0],
        [2.0, 5.0, 8.0, 11.0],
    ]
    assert len(payload["times"]) == 4


def test_curve_payload_keeps_a_change_in_a_later_component() -> None:
    times = [START + timedelta(hours=index) for index in range(5)]
    trace = DriverTrace(
        "demo",
        "ap_history",
        "index",
        np.array(times, dtype=object),
        np.array([[1, 1], [1, 1], [1, 9], [1, 1], [1, 1]], dtype=float),
    )
    payload = curve_payload(trace)
    assert len(payload["times"]) == 5
    assert payload["component_values"] == [[1.0] * 5, [1.0, 1.0, 9.0, 1.0, 1.0]]


def test_draw_perturbation_series_and_section() -> None:
    request = _request()
    metadata = _metadata()
    drivers = _drivers(request, metadata)
    current = _field(request, drivers, np.full(4, 3e-12))
    reference = _field(request, drivers, np.full(4, 1e-12))
    figure = draw_perturbation([current], [reference])
    assert len(figure.axes) == 1
    assert figure.axes[0].get_ylabel().startswith("Δρ")

    times = np.array([START + timedelta(hours=index) for index in range(2)], dtype=object)[:, None]
    section = SimulationRequest(
        model="demo",
        time=times,
        altitude_km=400.0,
        latitude=np.array([[0.0, 30.0, 60.0]]),
        longitude=np.array([[120.0, 120.0, 120.0]]),
    )
    section_drivers = _drivers(section, metadata)
    values = np.full(section.shape, 2e-12)
    figure = draw_perturbation(
        [_field(section, section_drivers, values)],
        [_field(section, section_drivers, np.full(section.shape, 1e-12))],
        axis="latitude",
    )
    assert len(figure.axes) == 2
    assert "Δρ" in figure.axes[0].get_title()


def test_draw_perturbation_requires_a_section_axis() -> None:
    metadata = _metadata()
    times = np.array([START + timedelta(hours=index) for index in range(2)], dtype=object)[:, None]
    section = SimulationRequest(
        model="demo",
        time=times,
        altitude_km=400.0,
        latitude=np.array([[0.0, 30.0]]),
        longitude=np.array([[120.0, 120.0]]),
    )
    values = np.full(section.shape, 2e-12)
    with pytest.raises(ValueError, match="section axis"):
        draw_perturbation(
            [_field(section, _drivers(section, metadata), values)],
            [_field(section, _drivers(section, metadata), np.full(section.shape, 1e-12))],
        )
