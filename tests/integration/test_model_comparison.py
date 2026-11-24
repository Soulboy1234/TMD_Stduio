from datetime import datetime

import numpy as np
import pytest
from pymsis import utils

from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.jb2008 import JB_REQUIREMENTS
from thermodensity.models.nrlmsis21 import MSIS_REQUIREMENTS
from thermodensity.services.model_service import ModelService

pytestmark = pytest.mark.native_model


def test_two_models_share_sampling_with_distinct_driver_inputs(tmp_path, monkeypatch):
    def unexpected_network(*args, **kwargs):
        raise AssertionError("Manual comparisons must not resolve native drivers")

    monkeypatch.setattr(utils, "get_f107_ap", unexpected_network)
    service = ModelService.from_config(data_root=tmp_path)
    stamp = datetime.fromisoformat("2025-01-01T12:00:00Z")
    points = dict(time=stamp, altitude_km=[[350], [400]], latitude=53.5, longitude=[122.3, -25.0])
    results = []
    for model, requirements, values in (
        ("nrlmsis21", MSIS_REQUIREMENTS[:3], (160, 170, 12)),
        ("jb2008", JB_REQUIREMENTS, (150, 155, 140, 145, 130, 133, 125, 127, 30)),
    ):
        # Synthetic software test drivers are kept independent for each model.
        drivers = {
            req.name: ManualValue(value, req.unit, req.time_tags(stamp)[0])
            for req, value in zip(requirements, values, strict=True)
        }
        results.append(
            service.calculate(
                model=model, driver_mode="manual", manual_drivers=drivers, chunk_size=2, **points
            )
        )
    msis, jb = results
    assert msis.request.shape == jb.request.shape == (2, 2)
    np.testing.assert_array_equal(msis.time_utc, jb.time_utc)
    np.testing.assert_array_equal(msis.longitude_deg, jb.longitude_deg)
    np.testing.assert_array_equal(msis.altitude_km, jb.altitude_km)
    assert np.all(np.isfinite(msis.temperature_k - jb.temperature_k))
    delta = msis.density_kg_m3 - jb.density_kg_m3
    assert np.all(np.isfinite(100.0 * delta / jb.density_kg_m3))
    assert np.any(delta != 0)
    for field, expected_count in zip(results, (3, 9), strict=True):
        run = service.history.get(field.run_id)
        assert len(run["inputs"]) == expected_count
    assert msis.run_id != jb.run_id
