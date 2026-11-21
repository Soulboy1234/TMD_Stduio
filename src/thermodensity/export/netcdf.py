"""NetCDF scientific output with explicit singleton time and altitude axes."""

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import xarray as xr

from thermodensity.compute.grid_runner import field_outputs
from thermodensity.core.grid import COORDINATE_SYSTEM, DENSITY_UNIT, GridRequest
from thermodensity.core.schemas import DensityField

FILE_SCHEMA_VERSION = "1.0"
DIMS = ("time", "altitude", "latitude", "longitude")


def write_netcdf(
    path: Path, request: GridRequest, field: DensityField, metadata: Mapping[str, Any]
) -> None:
    variables: dict[str, Any] = {}
    for name, values in field_outputs(field).items():
        unit = {
            "density": DENSITY_UNIT,
            "temperature": "K",
            "exospheric_temperature": "K",
        }.get(name, "m-3")
        variables[name] = (DIMS, np.asarray(values)[None, None], {"units": unit})
    stamp = request.time_utc
    dataset = xr.Dataset(
        variables
        | {
            "model_id": field.model_id,
            "model_version": field.model_version,
            "grid_resolution": ((), request.grid.resolution_deg, {"units": "degrees"}),
            "input_quality": json.dumps(metadata["quality_flags"]),
            "source_metadata": json.dumps(metadata["inputs"], sort_keys=True),
        },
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
            "run_metadata": json.dumps(dict(metadata), sort_keys=True),
        },
    )
    for key in (
        "software_version",
        "package_version",
        "git_commit",
        "reference",
        "runtime_seconds",
    ):
        if metadata.get(key) is not None:
            dataset.attrs[key] = metadata[key]
    dataset.to_netcdf(
        path,
        engine="h5netcdf",
        encoding={"time": {"units": "microseconds since 1970-01-01", "dtype": "int64"}},
    )
