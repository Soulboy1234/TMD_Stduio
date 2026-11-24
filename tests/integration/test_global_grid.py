from datetime import UTC, datetime

import numpy as np
import pytest
import xarray as xr

from thermodensity.compute.grid_runner import run_grid
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.export.netcdf import write_netcdf
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.services.model_service import ModelService

STAMP = datetime(2025, 1, 1, 12, tzinfo=UTC)


def test_global_axes():
    for resolution, shape in [(5, (37, 72)), (2, (91, 180)), (1, (181, 360))]:
        grid = GlobalGrid(resolution)
        assert grid.shape == shape
        assert grid.latitude[[0, -1]].tolist() == [-90, 90]
        assert grid.longitude[[0, -1]].tolist() == [-180, 180 - resolution]
        np.testing.assert_array_equal(np.diff(grid.longitude), resolution)
        np.testing.assert_array_equal(np.diff(grid.latitude), resolution)
    with pytest.raises(ValueError, match="resolution"):
        GlobalGrid(0.5)
    with pytest.raises(ValueError):
        GridRequest("nrlmsis21", "2025-01-01", 400)


def test_density_comparison_uses_relative_tolerance_only():
    assert 1.5e-12 != pytest.approx(2e-12, rel=1e-6, abs=0)
    assert 2e-12 * (1 + 5e-7) == pytest.approx(2e-12, rel=1e-6, abs=0)


def _scenario(service, model, chunk_size):
    request = GridRequest(model, STAMP, 400, driver_mode="manual", chunk_size=chunk_size)
    # Explicit synthetic values for offline software integration, not historical observations.
    metadata = service.registry.get(model).get_metadata()
    values = {
        item.name: ManualValue(
            65.0 if item.name == "dTc" else 10.0 if item.name == "Ap" else 145.0,
            item.unit,
            item.time_tags(STAMP)[0],
        )
        for item in metadata.required_drivers
    }
    return request, values


@pytest.mark.native_model
def test_nrlmsis_grid_to_netcdf(tmp_path, monkeypatch):
    service = ModelService.from_config(data_root=tmp_path)
    request, manual = _scenario(service, "nrlmsis21", 997)
    adapter = service.registry.get(request.model)
    calls = []
    calculate = adapter.calculate

    def observe(part, drivers):
        calls.append(part.shape)
        return calculate(part, drivers)

    monkeypatch.setattr(adapter, "calculate", observe)
    prepared = service.prepare(request.point_request(), manual)
    field = run_grid(request, prepared.adapter, prepared.drivers)
    assert calls == [(997,)] * 16 + [(428,)]
    assert field.density_kg_m3.shape == (91, 180)
    assert np.all((field.density_kg_m3 > 1e-14) & (field.density_kg_m3 < 1e-10))
    for i, j in [(0, 179), (90, 0), (27, 134), divmod(997, 180), (90, 179)]:
        point = service.calculate(
            model=request.model,
            time=STAMP,
            altitude_km=400,
            latitude=request.grid.latitude[i],
            longitude=request.grid.longitude[j],
            driver_mode="manual",
            manual_drivers=manual,
        )
        assert point.density_kg_m3 == pytest.approx(field.density_kg_m3[i, j], rel=1e-6, abs=0)
    dataset_path = tmp_path / "density.nc"
    write_netcdf(dataset_path, request, field, {"inputs": [], "quality_flags": ["unknown"]})
    with xr.open_dataset(dataset_path, engine="h5netcdf") as data:
        assert data.density.dims == ("time", "altitude", "latitude", "longitude")
        assert data.density.shape == (1, 1, 91, 180)
        assert data.density.attrs["units"] == "kg m-3"
        assert data.temperature.attrs["units"] == "K"
        assert data.NO.attrs["units"] == "m-3"
        np.testing.assert_array_equal(data.latitude, request.grid.latitude)
        np.testing.assert_array_equal(data.longitude, request.grid.longitude)
        np.testing.assert_array_equal(data.density.values[0, 0], field.density_kg_m3)
        np.testing.assert_array_equal(data.NO.values[0, 0], field.species_number_density["NO"])


@pytest.mark.native_model
def test_jb2008_grid_blocks_match_point_and_preserve_temperature(tmp_path):
    service = ModelService.from_config(data_root=tmp_path)
    request, manual = _scenario(service, "jb2008", 997)
    prepared = service.prepare(request.point_request(), manual)
    field = run_grid(request, prepared.adapter, prepared.drivers)
    alternate, _ = _scenario(service, "jb2008", 16384)
    other = run_grid(alternate, prepared.adapter, prepared.drivers)
    np.testing.assert_array_equal(field.density_kg_m3, other.density_kg_m3)
    np.testing.assert_array_equal(field.temperature_k, other.temperature_k)
    np.testing.assert_array_equal(field.exospheric_temperature_k, other.exospheric_temperature_k)
    assert np.all((field.density_kg_m3 > 1e-14) & (field.density_kg_m3 < 1e-10))
    i, j = divmod(997, 180)
    point = service.calculate(
        model=request.model,
        time=STAMP,
        altitude_km=400,
        latitude=request.grid.latitude[i],
        longitude=request.grid.longitude[j],
        driver_mode="manual",
        manual_drivers=manual,
    )
    assert field.density_kg_m3[i, j] == point.density_kg_m3
    assert field.exospheric_temperature_k[i, j] == point.exospheric_temperature_k
