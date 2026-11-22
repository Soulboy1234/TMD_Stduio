from datetime import UTC, datetime

import numpy as np
import pytest

from thermodensity.core.exceptions import DriverError
from thermodensity.core.schemas import DensityField, QualityPolicy, SimulationRequest, SourceRecord
from thermodensity.models.base import DriverMode, DriverRequirement, ModelMetadata
from thermodensity.models.drivers.manual import ManualDriverProvider, ManualValue
from thermodensity.models.drivers.resolver import DriverResolver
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
