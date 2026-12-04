from datetime import UTC, datetime

import numpy as np
import pytest

from thermodensity.core.exceptions import DriverError
from thermodensity.core.schemas import DensityField, QualityPolicy, SimulationRequest, SourceRecord
from thermodensity.models.base import DriverMode, DriverRequirement, ModelMetadata
from thermodensity.models.drivers.manual import ManualDriverProvider, ManualValue
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.nrlmsis21 import MSIS_REQUIREMENTS, Nrlmsis21
from thermodensity.models.registry import ModelRegistry


def request(**overrides):
    args = dict(
        model="sample",
        time="2025-01-01T08:00:00+08:00",
        altitude_km=400,
        latitude=53.5,
        longitude=122.3,
        driver_mode="manual",
    )
    return SimulationRequest(**(args | overrides))


def requirement():
    return DriverRequirement("flux", "sfu", "at request time", lambda t: (t,), 10, 500)


def metadata():
    return ModelMetadata(
        "sample",
        "Sample",
        "1.0",
        None,
        "local",
        "local",
        (100, 1000),
        (requirement(),),
        frozenset({DriverMode.MANUAL}),
    )


def test_broadcast_utc_and_density_shape():
    sampling = request(
        time=np.array([["2025-01-01"], ["2025-01-02"]], dtype="datetime64[ns]"),
        altitude_km=[300, 400, 500],
    )
    assert sampling.shape == (2, 3)
    assert sampling.time_utc[1, 2] == datetime(2025, 1, 2, tzinfo=UTC)
    assert not sampling.altitude_km.flags.writeable
    assert DensityField(sampling, "1.0", np.full((2, 3), 1e-12)).density_kg_m3.shape == (2, 3)
    assert isinstance(DensityField(request(), "1.0", 1e-12).density_kg_m3, float)
    with pytest.raises(ValueError, match="shape"):
        DensityField(sampling, "1.0", np.full((3, 2), 1e-12))


@pytest.mark.parametrize(
    "overrides",
    [
        {"time": "2025-01-01"},
        {"time": np.datetime64("NaT")},
        {"latitude": 91},
        {"longitude": float("nan")},
        {"altitude_km": []},
        {"latitude": [10, 20], "longitude": [0, 1, 2]},
    ],
)
def test_invalid_request(overrides):
    with pytest.raises(ValueError):
        request(**overrides)


@pytest.mark.parametrize("density", [float("inf"), float("nan"), 0, -1])
def test_invalid_density(density):
    with pytest.raises(ValueError, match="density"):
        DensityField(request(), "1.0", density)


def test_modes_and_manual_time_validation():
    resolver = DriverResolver({}, ManualDriverProvider())
    with pytest.raises(DriverError, match="automatic"):
        resolver.resolve(metadata(), request(driver_mode="automatic"))
    with pytest.raises(DriverError, match="missing"):
        resolver.resolve(metadata(), request(), {})
    with pytest.raises(DriverError, match="unit"):
        resolver.resolve(metadata(), request(), {"flux": ManualValue(100, "K", request().time_utc)})
    with pytest.raises(DriverError, match="time tag"):
        resolver.resolve(
            metadata(), request(), {"flux": ManualValue(100, "sfu", "2025-01-02T00:00:00Z")}
        )
    result = resolver.resolve(
        metadata(), request(), {"flux": ManualValue(100, "sfu", "2025-01-01T00:00:00Z")}
    )
    assert result.values["flux"].item() == 100
    assert result.provenance[0].data_source == "user"
    assert result.provenance[0].source_version is None


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        (("provisional", "quicklook", "provisional"), ("flux 驱动：临时、快报",)),
        (("valid", "derived"), ()),
    ],
)
def test_driver_warning_summary_preserves_quality_distinctions(flags, expected):
    sampling = request()
    source = SourceRecord(
        "fixture", "sample", quality_flags=flags, interpolation_status="model_linear"
    )
    drivers = DriverResolver({}).resolve(
        metadata(), sampling, {"flux": ManualValue(100, "sfu", sampling.time_utc, source)}
    )
    assert drivers.quality_warnings() == expected


def test_substituted_drivers_are_not_treated_as_interpolation():
    source = SourceRecord(
        "fixture", "sample", quality_flags=("substituted",), interpolation_status="substituted"
    )
    assert source.quality_conditions() == frozenset({"substituted"})
    drivers = DriverResolver({}).resolve(
        metadata(), request(), {"flux": ManualValue(100, "sfu", request().time_utc, source)}
    )
    assert drivers.quality_warnings() == ("flux 驱动：射电暴替换",)


def test_registry_rejects_duplicate_and_unknown():
    class Sample:
        def get_metadata(self):
            return metadata()

    with pytest.raises(ValueError, match="duplicate"):
        ModelRegistry([Sample(), Sample()])
    with pytest.raises(ValueError, match="Unknown"):
        ModelRegistry([Sample()]).get("other")


@pytest.mark.parametrize(
    "source,policy",
    [
        (
            SourceRecord("test", "forecast", prediction_status="predicted"),
            QualityPolicy(allow_predicted=True),
        ),
        (
            SourceRecord("test", "filled", quality_flags=("interpolated",)),
            QualityPolicy(allow_interpolated=True),
        ),
        (SourceRecord("test", "early", quality_flags=("provisional",)), QualityPolicy()),
    ],
)
def test_quality_authorization_is_reflected_in_driver_provenance(source, policy):
    resolver = DriverResolver({})
    param = {"flux": ManualValue(100, "sfu", request().time_utc, source)}
    permissive = resolver.resolve(metadata(), request(quality_policy=policy), param)
    assert permissive.provenance[0].sources == (source,)
    with pytest.raises(DriverError, match="quality policy rejected"):
        resolver.resolve(
            metadata(), request(quality_policy=QualityPolicy(allow_provisional=False)), param
        )


def test_prediction_rejection_explains_why():
    resolver = DriverResolver({})
    source = SourceRecord("test", "forecast", prediction_status="predicted")
    param = {"flux": ManualValue(100, "sfu", request().time_utc, source)}
    with pytest.raises(DriverError, match=r"quality policy rejected flux from forecast.*predicted"):
        resolver.resolve(metadata(), request(), param)


@pytest.mark.parametrize(
    "source",
    [
        SourceRecord("test", "flag", quality_flags=("predicted",)),
        SourceRecord("test", "status", quality_flags=("valid",), prediction_status="predicted"),
        SourceRecord(
            "test", "aligned", quality_flags=("predicted",), prediction_status="predicted"
        ),
    ],
)
def test_prediction_quality_has_one_policy_and_warning_interpretation(source):
    resolver = DriverResolver({})
    param = {"flux": ManualValue(100, "sfu", request().time_utc, source)}
    with pytest.raises(DriverError, match="includes predicted data"):
        resolver.resolve(metadata(), request(), param)
    accepted = resolver.resolve(
        metadata(), request(quality_policy=QualityPolicy(allow_predicted=True)), param
    )
    assert accepted.provenance[0].sources == (source,)
    assert accepted.quality_warnings() == ("flux 驱动：预报",)


def test_prediction_quality_rejects_conflicting_evidence():
    source = SourceRecord(
        "test", "conflict", quality_flags=("predicted",), prediction_status="not_predicted"
    )
    with pytest.raises(DriverError, match="Conflicting quality evidence"):
        DriverResolver({}).resolve(
            metadata(),
            request(quality_policy=QualityPolicy(allow_predicted=True)),
            {"flux": ManualValue(100, "sfu", request().time_utc, source)},
        )


def test_quiet_reference_derives_the_ap_history_from_daily_ap():
    declared = {rule.name: rule for rule in MSIS_REQUIREMENTS}
    # 合成参考按稳定平均活动水平处理：3 h 历史六列取日 Ap 常数，不单独输入。
    assert declared["ap_history"].quiet_reference_from == "Ap"
    assert declared["ap_history"].quiet_reference_from in declared
    assert [rule.name for rule in MSIS_REQUIREMENTS if rule.quiet_reference_from] == ["ap_history"]


@pytest.mark.parametrize("bad", [8, [8]])
def test_storm_history_requires_six_explicit_physical_components(bad):
    sampling = request(model="nrlmsis21", model_options={"geomagnetic_activity": "storm"})
    values = {
        rule.name: ManualValue(
            [8, 8, 8, 8, 8, 8] if rule.width == 6 else 100,
            rule.unit,
            rule.time_tags(sampling.time_utc.item())
            if rule.tag_count > 1
            else rule.time_tags(sampling.time_utc.item())[0],
        )
        for rule in MSIS_REQUIREMENTS
    }
    values["ap_history"] = ManualValue(
        bad, "index", MSIS_REQUIREMENTS[3].time_tags(sampling.time_utc.item())
    )
    with pytest.raises(DriverError, match="trailing axis of width 6"):
        DriverResolver({}).resolve(Nrlmsis21().get_metadata(), sampling, values)


@pytest.mark.parametrize("history", [[8] * 6, [1, 2, 3, 4, 5, 6]])
def test_storm_history_preserves_explicit_components(monkeypatch, history):
    sampling = request(
        model="nrlmsis21",
        longitude=[122.3, 123.3],
        model_options={"geomagnetic_activity": "storm"},
    )
    values = {
        rule.name: ManualValue(
            history if rule.width == 6 else 100,
            rule.unit,
            rule.time_tags(sampling.time_utc.flat[0])
            if rule.tag_count > 1
            else rule.time_tags(sampling.time_utc.flat[0])[0],
        )
        for rule in MSIS_REQUIREMENTS
    }
    adapter = Nrlmsis21()
    drivers = DriverResolver({}).resolve(adapter.get_metadata(), sampling, values)
    calls = []

    def kernel(*args, **kwargs):
        calls.append(kwargs["aps"].copy())
        result = np.ones((2, 11), dtype=float)
        result[:, 0] = 1e-12
        return result

    monkeypatch.setattr("thermodensity.models.nrlmsis21.pymsis.calculate", kernel)
    assert adapter.validate_inputs(sampling, drivers).allowed
    adapter.calculate(sampling, drivers)
    expected = np.array([[100, *history], [100, *history]])
    np.testing.assert_array_equal(calls[0], expected)


def test_daily_mode_repeats_daily_ap_across_all_seven_columns(monkeypatch):
    sampling = request(
        model="nrlmsis21",
        model_options={"geomagnetic_activity": "daily"},
    )
    values = {
        rule.name: ManualValue(
            7 if rule.name == "Ap" else 100,
            rule.unit,
            rule.time_tags(sampling.time_utc.item())[0],
        )
        for rule in MSIS_REQUIREMENTS[:3]
    }
    adapter = Nrlmsis21()
    drivers = DriverResolver({}).resolve(adapter.get_metadata(), sampling, values)
    calls = []

    def kernel(*args, **kwargs):
        calls.append(kwargs["aps"].copy())
        result = np.ones((1, 11), dtype=float)
        result[:, 0] = 1e-12
        return result

    monkeypatch.setattr("thermodensity.models.nrlmsis21.pymsis.calculate", kernel)
    assert adapter.validate_inputs(sampling, drivers).allowed
    adapter.calculate(sampling, drivers)
    np.testing.assert_array_equal(calls[0], np.full((1, 7), 7.0))


def test_nrlmsis_rejects_microseconds_before_native_call():
    sampling = request(model="nrlmsis21", time="2025-01-01T00:00:00.000001Z")
    values = {
        rule.name: ManualValue(100, rule.unit, rule.time_tags(sampling.time_utc.item())[0])
        for rule in MSIS_REQUIREMENTS[:3]
    }
    adapter = Nrlmsis21()
    drivers = DriverResolver({}).resolve(adapter.get_metadata(), sampling, values)
    report = adapter.validate_inputs(sampling, drivers)
    assert not report.allowed and "whole-second UTC" in report.errors[0]
