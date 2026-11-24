"""Verify both real grid kernels and scientific export files from archived drivers."""

import argparse
import json
import platform
import resource
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from importlib.metadata import PackageNotFoundError, distribution, version
from importlib.util import find_spec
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
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.result import encode_json, field_outputs
from thermodensity.core.schemas import DensityField
from thermodensity.models.base import DensityModel, ModelStatus
from thermodensity.models.jb2008 import Jb2008
from thermodensity.models.nrlmsis21 import Nrlmsis21
from thermodensity.models.registry import ModelRegistry
from thermodensity.services.export_service import GridExportService
from thermodensity.services.simulation_service import SimulationService
from thermodensity.workers.compute_worker import Progress

STAMP = "2025-01-01T12:00:00Z"
CHUNK_SIZE = 997
DIMENSIONS = ("time", "altitude", "latitude", "longitude")


@dataclass(frozen=True)
class D7Implementation:
    model_id: str
    name: str
    adapter_type: type[DensityModel]
    model_version: str
    package: str
    package_version: str
    backend_files: tuple[tuple[str, str], ...]
    outstanding_rights: str
    research_use_basis: str | None = None


# Observed artifacts and rights findings, with sources in docs/RELEASE_RIGHTS.md.
# Record a research use basis here only after reviewing the rights for these exact files.
D7_IMPLEMENTATIONS = (
    D7Implementation(
        "nrlmsis21",
        "NRLMSIS 2.1",
        Nrlmsis21,
        "2.1",
        "pymsis",
        "0.13.0",
        (
            (
                "pymsis/msis.py",
                "4c1cdb01459d374f13bf0ed7edfb3062e7e9e50f18f39858850000c8e647bdbb",
            ),
            (
                "pymsis/msis21f.cpython-311-darwin.so",
                "650349be62f46b32f4dbdfd5b9eebc660576377408a03ab1fa754d8df4759929",
            ),
            (
                "pymsis/msis21.parm",
                "a322a749f368e73117dd20f3fdcf7389dabc5509f4c27073cc5580999381b508",
            ),
        ),
        "packaged Fortran changes and NRL license obligations need confirmation",
    ),
    D7Implementation(
        "jb2008",
        "JB2008",
        Jb2008,
        "2008",
        "pyatmos",
        "1.2.7",
        (
            (
                "pyatmos/jb2008/JB2008_subfunc.py",
                "8c51440ceb0fc8ec5ca97108ac75baafec17ccee7dc98b34ef975db641b1f816",
            ),
            (
                "pyatmos/utils/Const.py",
                "1d9b7c67fccb3bf49091b55ccef3e69be7c037ca8ab53a54e55bb23767ea2923",
            ),
        ),
        "authorization for the Bowman translation and use with SET drivers needs confirmation",
    ),
)


def d7_blockers(registry: ModelRegistry) -> list[str]:
    blockers = []
    for implementation in D7_IMPLEMENTATIONS:
        name = implementation.name
        try:
            adapter = registry.get(implementation.model_id)
        except ValueError:
            blockers.append(f"{name}: missing from ModelRegistry")
            continue
        metadata = adapter.get_metadata()
        if metadata.status != ModelStatus.AVAILABLE:
            blockers.append(f"{name}: status is {metadata.status}; D.7 requires available")
        if (
            type(adapter) is not implementation.adapter_type
            or metadata.model_version != implementation.model_version
            or metadata.package_name != implementation.package
            or metadata.package_version != implementation.package_version
        ):
            blockers.append(
                f"{name}: unreviewed implementation {type(adapter).__name__} "
                f"{metadata.model_version} via {metadata.package_name} {metadata.package_version}; "
                f"expected {implementation.adapter_type.__name__} {implementation.model_version} "
                f"via {implementation.package} {implementation.package_version}"
            )
        try:
            installed = distribution(implementation.package)
            package_init = Path(str(installed.locate_file(f"{implementation.package}/__init__.py")))
            imported = find_spec(implementation.package)
            if (
                imported is None
                or imported.origin is None
                or Path(imported.origin).resolve() != package_init.resolve()
            ):
                blockers.append(f"{name}: import does not resolve to the reviewed distribution")
            for relative_path, expected in implementation.backend_files:
                path = Path(str(installed.locate_file(relative_path)))
                if not path.is_file() or file_sha256(path) != expected:
                    blockers.append(f"{name}: backend fingerprint mismatch for {relative_path}")
        except (PackageNotFoundError, OSError) as error:
            blockers.append(f"{name}: cannot verify installed backend ({error})")
        if not implementation.research_use_basis:
            blockers.append(
                f"{name}: missing local academic non-commercial research basis; "
                f"{implementation.outstanding_rights} (see docs/RELEASE_RIGHTS.md)"
            )
    return blockers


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


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--d7", action="store_true", help="Require both reviewed, available models")
    args = parser.parse_args(argv)
    if args.d7 and not __debug__:
        parser.error("D.7 requires Python assertions to be enabled")
    root = args.data_root.resolve()
    service = SimulationService.from_config(data_root=root)
    if args.d7 and (blockers := d7_blockers(service.models.registry)):
        parser.error("D.7 blocked:\n  " + "\n  ".join(blockers))
    grid = GlobalGrid(resolution_deg=2)
    jobs = (
        GridRequest(
            "nrlmsis21",
            STAMP,
            400,
            grid,
            driver_mode="database",
            synchronize=False,
            chunk_size=CHUNK_SIZE,
        ),
        GridRequest("jb2008", STAMP, 400, grid, driver_mode="automatic", chunk_size=CHUNK_SIZE),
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
            if args.d7:
                assert source["status"] == "success", f"{job.model}: D.7 requires a cold run"
                assert source["calculation_metadata"]["model_status"] == ModelStatus.AVAILABLE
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
            if args.d7:
                checks[job.model].update(
                    {
                        "model_status": source["calculation_metadata"]["model_status"],
                        "model_version": source["model_version"],
                        "package_version": source["package_version"],
                        "git_commit": source["git_commit"],
                        "result_hash": source["result_hash"],
                        "output_sha256": source["output_sha256"],
                        "inputs": source["inputs"],
                    }
                )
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
