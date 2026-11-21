from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.nrlmsis21 import MSIS_REQUIREMENTS
from thermodensity.services.model_service import ModelService


@pytest.mark.parametrize(
    "day,seconds,alt,lat,lon,f107,f107a,ap,rho_cgs,temp,he_cgs",
    [
        ("1975-04-22", 24270, 205.5, -17.1, -118.0, 67.5, 70.7, 15, 0.1131e-12, 675, 0.1291e8),
        ("1986-05-10", 22044, 206.1, -21.6, 99.3, 68.5, 72.5, 6, 0.1330e-12, 771.75, 0.1548e8),
        ("1974-02-26", 42345, 209.8, 63.4, -59.9, 80.2, 79.6, 28, 0.1300e-12, 848.01, 0.7989e7),
    ],
)
def test_nrl_fortran_reference(
    tmp_path: Path, day, seconds, alt, lat, lon, f107, f107a, ap, rho_cgs, temp, he_cgs
):
    # NRL Fortran double-precision reference distributed as msis2.1_test_ref_dp.txt.
    stamp = datetime.fromisoformat(day + "T00:00:00Z") + timedelta(seconds=seconds)
    inputs = {
        requirement.name: ManualValue(value, requirement.unit, requirement.time_tags(stamp)[0])
        for requirement, value in zip(MSIS_REQUIREMENTS[:3], (f107, f107a, ap), strict=True)
    }
    service = ModelService.from_config(data_root=tmp_path)
    output = service.calculate(
        model="nrlmsis21",
        time=stamp,
        altitude_km=alt,
        latitude=lat,
        longitude=lon,
        driver_mode="manual",
        manual_drivers=inputs,
    )
    np.testing.assert_allclose(
        [output.density_kg_m3, output.temperature_k, output.species_number_density["He"]],
        [rho_cgs * 1e3, temp, he_cgs * 1e6],
        rtol=2e-3,
    )
    run = service.history.get(output.run_id)
    assert run["model_version"] == "2.1"
    assert run["calculation_metadata"]["geomagnetic_activity"] == 1
    assert {item["parameter"] for item in run["inputs"]} == {"F10.7", "F10.7_81d", "Ap"}
