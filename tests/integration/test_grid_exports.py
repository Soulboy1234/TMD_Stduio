import json

import cartopy
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest
import xarray as xr
from PIL import Image
from test_global_grid import _scenario

from thermodensity.core.files import file_sha256
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.services import export_service
from thermodensity.services.export_service import GridExportService
from thermodensity.services.simulation_service import SimulationService

pytestmark = pytest.mark.native_model


def test_bundle_readback_and_atomic_failure(tmp_path, monkeypatch):
    # Cartopy must only access local resources. Downloads fail even if a URL is configured.
    monkeypatch.setitem(cartopy.config, "pre_existing_data_dir", tmp_path / "missing")
    monkeypatch.setitem(cartopy.config, "data_dir", tmp_path / "missing")

    def no_network(*args, **kwargs):
        pytest.fail("Map rendering attempted to download data")

    downloader = cartopy.config["downloaders"][("shapefiles", "natural_earth")]
    monkeypatch.setattr(downloader, "acquire_resource", no_network)
    model_service = SimulationService.from_config(data_root=tmp_path / "data")
    jobs = []
    manual = {}
    for model in ("nrlmsis21", "jb2008"):
        request, values = _scenario(model_service.models, model, 701)
        jobs.append(GridRequest(model, request.time, 400, GlobalGrid(5), driver_mode="manual"))
        manual[model] = values
    fields = model_service.run(jobs, manual)
    exports = GridExportService(model_service.history)
    output = tmp_path / "exports"

    def disk_error(*args):
        raise OSError("test simulated export failure")

    with monkeypatch.context() as fail:
        fail.setattr(export_service, "write_table", disk_error)
        with pytest.raises(OSError, match="export failure"):
            exports.export(fields, output)
    assert not list(output.iterdir())
    assert model_service.history.get(fields[0].run_id)["artifacts"] == []

    bundle = exports.export(fields, output, projection="robinson")
    summary_path = bundle / "summary.json"
    summary = json.loads(summary_path.read_text())
    assert summary["map_warnings"]
    assert summary["colormap"] == "jet"
    assert len(summary["comparisons"]) == 3
    for field in fields:
        path = bundle / field.model_id
        with xr.open_dataset(path.with_suffix(".nc"), engine="h5netcdf") as ds:
            np.testing.assert_array_equal(ds.density.values[0, 0], field.density_kg_m3)
            assert ds.density.shape == (1, 1, 37, 72)
            assert ds.attrs["package_version"] == field.calculation_metadata["package_version"]
            assert json.loads(ds.source_metadata.item())[0]["driver_time_tags"]
            if field.model_id == "jb2008":
                assert ds.exospheric_temperature.attrs["units"] == "K"
            assert ds.attrs["git_commit"]

        csv = pd.read_csv(path.with_suffix(".csv"), float_precision="round_trip")
        parquet = pd.read_parquet(path.with_suffix(".parquet"))
        for table in (csv, parquet):
            assert len(table) == 37 * 72
            assert not table.duplicated(
                ["model", "time_utc", "altitude_km", "latitude", "longitude"]
            ).any()
            np.testing.assert_array_equal(table.density_kg_m3, field.density_kg_m3.ravel())
            np.testing.assert_array_equal(table.latitude, field.latitude_deg.ravel())
            np.testing.assert_array_equal(table.longitude, field.longitude_deg.ravel())
        assert b"thermodensity:run" in pq.read_schema(path.with_suffix(".parquet")).metadata

        with Image.open(path.with_suffix(".png")) as pic:
            pic.load()
            assert pic.format == "PNG"
            assert pic.info["dpi"] == pytest.approx((300, 300), abs=0.03)
            assert json.loads(pic.info["Description"])["colormap"] == "jet"
        record = model_service.history.get(field.run_id)
        assert str(record["task_id"]) == summary["runs"][0]["task_id"]
        for artifact in record["artifacts"]:
            assert artifact["sha256"] == file_sha256(bundle / artifact["path"].split("/")[-1])
        assert any(artifact["path"].endswith("summary.json") for artifact in record["artifacts"])

    with xr.open_dataset(bundle / "comparison.nc", engine="h5netcdf") as comparison:
        b = fields[1].density_kg_m3
        delta = fields[0].density_kg_m3 - b
        np.testing.assert_array_equal(comparison.absolute_difference.values[0, 0], delta)
        np.testing.assert_allclose(comparison.relative_difference.values[0, 0], 100 * delta / b)
        np.testing.assert_allclose(
            comparison.log10_ratio.values[0, 0], np.log10(fields[0].density_kg_m3 / b)
        )
    assert (bundle / "paired.png").is_file()
    assert (bundle / "log10_ratio.png").is_file()


def test_headless_cli_with_manual_file(tmp_path, capsys, monkeypatch):
    from thermodensity.app import simulation_cli

    root = tmp_path / "cli-data"
    service = SimulationService.from_config(data_root=root)
    _, manual = _scenario(service.models, "nrlmsis21", 1024)
    drivers = tmp_path / "drivers.json"
    drivers.write_text(
        json.dumps(
            {
                "nrlmsis21": {
                    name: {
                        "values": entry.values,
                        "unit": entry.unit,
                        "time_tags": entry.time_tags.isoformat(),
                    }
                    for name, entry in manual.items()
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "thermodensity-grid",
            "--data-root",
            str(root),
            "--model",
            "nrlmsis21:manual",
            "--manual-drivers",
            str(drivers),
            "--time",
            "2025-01-01T12:00:00Z",
            "--altitude",
            "400",
            "--resolution",
            "5",
            "--scale",
            "linear",
            "--progress",
        ],
    )
    assert simulation_cli.main() == 0
    logs = capsys.readouterr()
    from pathlib import Path

    result = json.loads(logs.out)
    bundle = Path(result["bundle"])
    info = json.loads((bundle / "summary.json").read_text())
    assert info["scale"] == "linear"
    assert info["comparisons"] == []
    assert str(info["runs"][0]["inputs"][0]["source_records"][0]["file_hash"]) == file_sha256(
        drivers
    )
    assert "computing nrlmsis21" in logs.err
