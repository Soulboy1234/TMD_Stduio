"""NetCDF scientific output with explicit singleton time and altitude axes."""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import xarray as xr

from thermodensity.compute.comparison import Difference
from thermodensity.core.grid import COORDINATE_SYSTEM, GridRequest
from thermodensity.core.result import encode_json, field_outputs
from thermodensity.core.schemas import DENSITY_UNIT, DensityField

FILE_SCHEMA_VERSION = "1.0"
DIMS = ("time", "altitude", "latitude", "longitude")


def _dataset(request: GridRequest, variables: dict[str, Any], **attrs: Any) -> xr.Dataset:
    stamp = request.time_utc
    return xr.Dataset(
        variables,
        coords={
            "time": (
                "time",
                np.array([stamp.replace(tzinfo=None)], dtype="datetime64[us]"),
                {"standard_name": "time", "time_zone": "UTC"},
            ),
            "altitude": (
                "altitude",
                [request.altitude_km],
                {"units": "km", "standard_name": "altitude", "positive": "up"},
            ),
            "latitude": (
                "latitude",
                request.grid.latitude,
                {"units": "degrees_north", "standard_name": "latitude"},
            ),
            "longitude": (
                "longitude",
                request.grid.longitude,
                {"units": "degrees_east", "standard_name": "longitude"},
            ),
        },
        attrs={
            "schema_version": FILE_SCHEMA_VERSION,
            "software": "ThermoDensity Studio",
            "time_utc": stamp.isoformat(),
            "altitude_km": request.altitude_km,
            "coordinate_system": COORDINATE_SYSTEM,
            "created_at_utc": datetime.now(UTC).isoformat(),
            **attrs,
        },
    )


def _write(path: Path, dataset: xr.Dataset) -> None:
    dataset.to_netcdf(
        path,
        engine="h5netcdf",
        encoding={"time": {"units": "microseconds since 1970-01-01", "dtype": "int64"}},
    )


def write_netcdf(
    path: Path, request: GridRequest, field: DensityField, metadata: Mapping[str, Any]
) -> None:
    variables: dict[str, Any] = {}
    for name, values in field_outputs(field).items():
        unit = {
            "density": DENSITY_UNIT,
            "density_std": DENSITY_UNIT,
            "temperature": "K",
            "exospheric_temperature": "K",
        }.get(name, "m-3")
        variables[name] = (DIMS, np.asarray(values)[None, None], {"units": unit})
    variables.update(
        {
            "model_id": field.model_id,
            "model_version": field.model_version,
            "grid_resolution": ((), request.grid.resolution_deg, {"units": "degrees"}),
            "input_quality": encode_json(metadata["quality_flags"]),
            "source_metadata": encode_json(metadata["inputs"]),
        }
    )
    attrs = {
        key: metadata[key]
        for key in (
            "software_version",
            "package_version",
            "git_commit",
            "reference",
            "runtime_seconds",
        )
        if metadata.get(key) is not None
    }
    _write(path, _dataset(request, variables, run_metadata=encode_json(dict(metadata)), **attrs))


def write_comparison_netcdf(
    path: Path,
    request: GridRequest,
    differences: Sequence[Difference],
    runs: Sequence[Mapping[str, Any]],
) -> None:
    variables = {
        item.name: (
            DIMS,
            item.values[None, None],
            {
                "units": item.unit,
                "formula": item.formula,
                "mask_reasons": encode_json(item.invalid),
            },
        )
        for item in differences
    }
    _write(
        path,
        _dataset(
            request,
            variables,
            model_a=runs[0]["model_id"],
            model_b=runs[1]["model_id"],
            run_metadata=encode_json(list(runs)),
        ),
    )
