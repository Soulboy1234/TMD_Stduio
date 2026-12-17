"""Numerical reference cases from Orekit's JB2008 legacy independent regression."""

from datetime import datetime
from itertools import product

import numpy as np
import pytest

from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.jb2008 import JB_REQUIREMENTS
from thermodensity.services.model_service import ModelService

# The reference harness selects its expectation before creating the service.
# Never infer the expected identity from the result that is being checked.
SPACEWX_SOURCE = "b18c1607239db881940a7b91635a7af39edc82306cf10854ec12080397227999"


def _check_identity(run, original):
    info = run["calculation_metadata"]
    if original:
        assert run["package_version"] == "SpaceWx-" + SPACEWX_SOURCE[:12]
        assert info["backend"] == "SpaceWx JB2008 original Fortran"
        assert info["source_sha256"] == SPACEWX_SOURCE
    else:
        assert run["package_version"] == "1.2.7"
        assert info["backend"] == "pyatmos JB2008 numerical kernel"
    assert info["package_version"] == run["package_version"]


def test_python_and_official_identities_cannot_be_exchanged():
    for original, name, version in (
        (False, "pyatmos JB2008 numerical kernel", "1.2.7"),
        (True, "SpaceWx JB2008 original Fortran", "SpaceWx-" + SPACEWX_SOURCE[:12]),
    ):
        info = {"backend": name, "package_version": version}
        if original:
            info["source_sha256"] = SPACEWX_SOURCE
        record = {"package_version": version, "calculation_metadata": info}
        _check_identity(record, original)
        with pytest.raises(AssertionError):
            _check_identity(record, not original)
        for field in info:
            with pytest.raises(AssertionError):
                _check_identity(
                    {**record, "calculation_metadata": {**info, field: "other"}}, original
                )


# Orekit bdf730121dae7f63db84bcbe6d9bf342d18d7a20, JB2008Test LegacyInputParams.
# This is the source test's unrounded driver precision and its own tolerance.
LEGACY = [
    (
        "2004-11-07T00:06:33Z",
        398.91,
        73.46,
        -85.24,
        (128.80, 105.60, 103.50, 103.80, 110.90, 106.90, 127.90, 112.90, 3),
        0.18730056e-11,
    ),
    (
        "2004-11-11T00:07:49.152000Z",
        374.56,
        29.37,
        46.43,
        (104.60, 105.70, 107.40, 103.70, 106.90, 107.10, 126.60, 113.20, 118),
        0.31821075e-11,
    ),
    (
        "2004-11-10T00:01:16.032000Z",
        389.83,
        38.83,
        -51.93,
        (140.90, 105.60, 108.60, 103.70, 110.00, 107.00, 125.60, 113.20, 327),
        0.67210914e-11,
    ),
]


def manual_drivers(stamp, drivers):
    return {
        requirement.name: ManualValue(value, requirement.unit, requirement.time_tags(stamp)[0])
        for requirement, value in zip(JB_REQUIREMENTS, drivers, strict=True)
    }


@pytest.mark.native_model
@pytest.mark.parametrize("time,alt,lon,lat,drivers,density", LEGACY)
def test_independent_legacy_points(tmp_path, pytestconfig, time, alt, lon, lat, drivers, density):
    stamp = datetime.fromisoformat(time)
    service = ModelService.from_config(data_root=tmp_path)
    result = service.calculate(
        model="jb2008",
        time=stamp,
        altitude_km=alt,
        latitude=lat,
        longitude=lon,
        driver_mode="manual",
        manual_drivers=manual_drivers(stamp, drivers),
    )
    assert result.density_kg_m3 == pytest.approx(density, rel=2e-5, abs=0)
    assert result.exospheric_temperature_k > 0
    assert not result.species_number_density
    run = service.history.get(result.run_id)
    assert len(run["inputs"]) == 9
    _check_identity(run, pytestconfig.getoption("--expect-spacewx-original"))


@pytest.mark.native_model
@pytest.mark.parametrize(
    "hour,dtc,alt,lon,lat,density,temperature",
    [
        (0, 50, 550, 120, -30, 0.23479e-12, 979.5),
        (12, 24, 250, 0, 0, 0.90025e-10, 1060.5),
        (21, 85, 550, 120, -30, 0.19877e-12, 952.8),
    ],
)
def test_set_fortran_grid_with_quantized_drivers(
    tmp_path, pytestconfig, hour, dtc, alt, lon, lat, density, temperature
):
    # This archive prints actual solar drivers rounded to whole sfu (FORMAT 9F8.0).
    # Check input-rounding sensitivity separately from the precise point regressions.
    stamp = datetime.fromisoformat(f"2023-04-01T{hour:02d}:00:00Z")
    rounded = np.array([129, 152, 120, 120, 172, 170, 170, 165])
    samples = np.array(list(product((-0.5, 0.5), repeat=8))) + rounded
    service = ModelService.from_config(data_root=tmp_path)
    result = service.calculate(
        model="jb2008",
        time=stamp,
        altitude_km=np.full(len(samples), alt),
        latitude=lat,
        longitude=lon,
        driver_mode="manual",
        manual_drivers=manual_drivers(stamp, (*samples.T, dtc)),
    )
    assert result.density_kg_m3.min() <= density <= result.density_kg_m3.max()
    assert result.temperature_k.min() - 0.05 <= temperature <= result.temperature_k.max() + 0.05
    _check_identity(
        service.history.get(result.run_id), pytestconfig.getoption("--expect-spacewx-original")
    )
