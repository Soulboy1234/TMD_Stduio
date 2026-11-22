"""Verify both real grid kernels and scientific export files from archived drivers."""

import argparse
import json
import platform
import resource
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from typing import Any
from unittest.mock import patch

import numpy as np
import pandas as pd
import xarray as xr
from PIL import Image

from thermodensity.compute.comparison import compare_fields
from thermodensity.compute.grid_runner import run_grid
from thermodensity.core.files import file_sha256
from thermodensity.core.grid import GridRequest
from thermodensity.core.result import encode_json, field_outputs
from thermodensity.core.schemas import DensityField
from thermodensity.services.export_service import GridExportService
from thermodensity.services.simulation_service import SimulationService
from thermodensity.workers.compute_worker import Progress

STAMP = "2025-01-01T12:00:00Z"
CHUNK_SIZE = 997
DIMENSIONS = ("time", "altitude", "latitude", "longitude")


def rss_bytes() -> int:
    maximum = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(maximum) * (1 if sys.platform == "darwin" else 1024)


def run_pair(
    service: SimulationService, jobs: Sequence[GridRequest]
) -> tuple[tuple[DensityField, ...], dict[str, Any]]:
    starts: dict[str, float] = {}
    durations: dict[str, float] = {}
    active: str | None = None

    def times(progress: Progress) -> None:
        nonlocal active
        if progress.stage in {"resolving_drivers", "completed"}:
            now = perf_counter()
            if active is not None:
                durations[active] = now - starts[active]
            active = progress.model
            if active is not None:
                starts[active] = now

    task = service.create_task(jobs, progress=times)
    start = perf_counter()
    fields = task.run()
    return fields, {
        "task_id": task.task_id,
        "wall_seconds": perf_counter() - start,
        "model_wall_seconds": durations,
        "process_peak_rss_bytes": rss_bytes(),
    }


def verify_points(
    service: SimulationService, request: GridRequest, field: DensityField
) -> dict[str, Any]:
    # This second calculation directly invokes the same kernel with a different block size.
    # Using the simulation service here would hit the existing numeric cache.
    prepared = service.models.prepare(request.point_request())
    alternate = run_grid(replace(request, chunk_size=4096), prepared.adapter, prepared.drivers)
    for name, values in field_outputs(field).items():
        np.testing.assert_allclose(values, field_outputs(alternate)[name], rtol=1e-6, atol=0)
    alternate_error = float(
        np.max(np.abs(np.asarray(field.density_kg_m3) / np.asarray(alternate.density_kg_m3) - 1))
    )
    shape = request.grid.shape
    samples = [
        0,
        shape[1] - 1,
        37 * shape[1] + 121,
        CHUNK_SIZE - 1,
        CHUNK_SIZE,
        request.grid.size - shape[1],
        request.grid.size - 1,
    ]
    points = []
    for row, column in (divmod(index, shape[1]) for index in samples):
        latitude, longitude = request.grid.latitude[row], request.grid.longitude[column]
        point = service.models.run(request.point_request(float(latitude), float(longitude)))
        for name, values in field_outputs(field).items():
            np.testing.assert_allclose(
                np.asarray(values)[row, column], field_outputs(point)[name], rtol=1e-6, atol=0
            )
        density = float(np.asarray(field.density_kg_m3)[row, column])
        points.append(
            {
                "row": row,
                "column": column,
                "latitude": float(latitude),
                "longitude": float(longitude),
                "density_kg_m3": density,
                "point_density_kg_m3": point.density_kg_m3,
                "point_run_id": point.run_id,
            }
        )
    return {
        "alternate_chunk_size": 4096,
        "max_relative_chunk_difference": alternate_error,
        "point_samples": points,
    }


def verify_export(bundle: Path, request: GridRequest, field: DensityField) -> dict[str, Any]:
    path = bundle / field.model_id
    density = np.asarray(field.density_kg_m3)
    # This broad sentinel is specific to the acceptance scene at 400 km.
    assert density.shape == (91, 180) and np.all((density > 1e-14) & (density < 1e-10))
    with xr.open_dataset(path.with_suffix(".nc"), engine="h5netcdf") as dataset:
        assert dataset.density.dims == DIMENSIONS
        assert dataset.density.attrs["units"] == "kg m-3"
        assert dataset.attrs["git_commit"] == field.calculation_metadata["git_commit"]
        np.testing.assert_array_equal(
            dataset.time.values, [np.datetime64(STAMP.removesuffix("Z"), "us")]
        )
        np.testing.assert_array_equal(dataset.altitude, [400])
        np.testing.assert_array_equal(dataset.latitude, request.grid.latitude)
        np.testing.assert_array_equal(dataset.longitude, request.grid.longitude)
        for name, output in field_outputs(field).items():
            np.testing.assert_array_equal(dataset[name].values[0, 0], output)
            units = {"density": "kg m-3", "temperature": "K", "exospheric_temperature": "K"}
            assert dataset[name].attrs["units"] == units.get(name, "m-3")
    table_counts = {}
    for name, table in (
        ("csv", pd.read_csv(path.with_suffix(".csv"), float_precision="round_trip")),
        ("parquet", pd.read_parquet(path.with_suffix(".parquet"))),
    ):
        coordinates = ["model", "time_utc", "altitude_km", "latitude", "longitude"]
        assert len(table) == 16380 and not table.duplicated(coordinates).any()
        assert table["model"].eq(field.model_id).all()
        assert table["time_utc"].eq(request.time_utc.isoformat()).all()
        assert table["altitude_km"].eq(400).all()
        np.testing.assert_array_equal(table.latitude, field.latitude_deg.ravel())
        np.testing.assert_array_equal(table.longitude, field.longitude_deg.ravel())
        np.testing.assert_array_equal(table.density_kg_m3, density.ravel())
        table_counts[name] = len(table)
    return {"shape": list(density.shape), "unique_table_rows": table_counts}


def verify_bundle(
    service: SimulationService, bundle: Path, fields: Sequence[DensityField]
) -> dict[str, Any]:
    comparison = {}
    with xr.open_dataset(bundle / "comparison.nc", engine="h5netcdf") as dataset:
        for item in compare_fields(fields[0], fields[1]):
            assert dataset[item.name].attrs["units"] == item.unit
            np.testing.assert_array_equal(dataset[item.name].values[0, 0], item.values)
            comparison[item.name] = {
                "unit": item.unit,
                "masked": item.masked_count,
                "min": float(item.values.min()),
                "max": float(item.values.max()),
            }
    images = {}
    for path in sorted(bundle.glob("*.png")):
        with Image.open(path) as img:
            img.load()
            assert img.format == "PNG" and all(abs(dpi - 300) < 0.03 for dpi in img.info["dpi"])
            images[path.name] = {"dpi": img.info["dpi"], "pixels": img.size}
    assert len(images) == 6
    for field in fields:
        assert field.run_id is not None
        record = service.history.get(field.run_id)
        assert record is not None
        assert len(record["artifacts"]) == 10
        for artifact in record["artifacts"]:
            assert file_sha256(Path(artifact["path"])) == artifact["sha256"]
    return {"comparison": comparison, "decoded_images": images}


def hardware() -> dict[str, Any]:
    result = {
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "packages": {
            name: version(name)
            for name in (
                "thermodensity-studio",
                "numpy",
                "duckdb",
                "pymsis",
                "pyatmos",
                "numba",
                "llvmlite",
                "pyerfa",
                "h5netcdf",
                "h5py",
                "pyarrow",
                "matplotlib",
                "cartopy",
                "pillow",
            )
        },
    }
    if sys.platform == "darwin":
        result["chip"] = subprocess.check_output(
            ["sysctl", "-n", "machdep.cpu.brand_string"], text=True
        ).strip()
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.data_root.resolve()
    service = SimulationService.from_config(data_root=root)
    jobs = (
        GridRequest(
            "nrlmsis21",
            STAMP,
            400,
            driver_mode="database",
            synchronize=False,
            chunk_size=CHUNK_SIZE,
        ),
        GridRequest("jb2008", STAMP, 400, driver_mode="automatic", chunk_size=CHUNK_SIZE),
    )
    before = rss_bytes()
    # These providers use existing DuckDB observations and a local SET manifest.
    with patch(
        "httpx.Client.send", side_effect=RuntimeError("Verification requires archived drivers")
    ):
        fields, initial = run_pair(service, jobs)
        hits, warm = run_pair(service, jobs)
        checks = {}
        for job, first, second in zip(jobs, fields, hits, strict=True):
            assert first.run_id is not None and second.run_id is not None
            source = service.history.get(first.run_id)
            hit = service.history.get(second.run_id)
            assert source is not None and hit is not None and hit["status"] == "cache_hit"
            assert source["result_hash"] == hit["result_hash"]
            assert source["output_sha256"] == hit["output_sha256"]
            owner = source["cached_from_run_id"] or source["run_id"]
            assert hit["cached_from_run_id"] == owner
            assert file_sha256(Path(source["output_path"])) == source["output_sha256"]
            for item in source["inputs"]:
                for record in item["source_records"]:
                    assert file_sha256(root / record["source_file"]) == record["file_hash"]
            checks[job.model] = {
                "initial_status": source["status"],
                "initial_run_id": first.run_id,
                "hit_run_id": second.run_id,
                "cached_from_run_id": owner,
                **verify_points(service, job, first),
            }
        bundle = GridExportService(service.history).export(fields, args.output or root / "exports")

    for job, field in zip(jobs, fields, strict=True):
        checks[job.model].update(verify_export(bundle, job, field))
    result = {
        "environment": hardware(),
        "peak_rss_before_grid_bytes": before,
        "first": initial,
        "repeat": warm,
        "checks": checks,
        "bundle": str(bundle),
        **verify_bundle(service, bundle, fields),
    }
    print(json.dumps(json.loads(encode_json(result)), indent=2))


if __name__ == "__main__":
    main()
