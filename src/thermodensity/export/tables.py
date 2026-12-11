"""One row per grid point with lossless density precision in both table formats."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from thermodensity.core.grid import GridRequest
from thermodensity.core.result import encode_json, field_outputs
from thermodensity.core.schemas import DensityField


def write_table(
    csv_path: Path,
    parquet_path: Path,
    request: GridRequest,
    field: DensityField,
    metadata: Mapping[str, Any],
) -> None:
    outputs = {
        "density": "density_kg_m3",
        "density_std": "density_std_kg_m3",
        "temperature": "temperature_k",
        "exospheric_temperature": "exospheric_temperature_k",
    }
    table = pd.DataFrame(
        {
            "model": field.model_id,
            "time_utc": request.time_utc.isoformat(),
            "altitude_km": request.altitude_km,
            "latitude": np.repeat(request.grid.latitude, request.grid.longitude.size),
            "longitude": np.tile(request.grid.longitude, request.grid.latitude.size),
            "run_id": field.run_id,
            "model_version": field.model_version,
            "package_version": metadata["package_version"],
            "software_version": metadata["software_version"],
            "git_commit": metadata["git_commit"],
            "driver_mode": field.driver_mode,
            "driver_source": ",".join(metadata["driver_sources"]),
            "quality_flags": ",".join(metadata["quality_flags"]),
            **{
                outputs.get(name, f"{name}_m3"): np.asarray(values).ravel()
                for name, values in field_outputs(field).items()
            },
        }
    )
    table.to_csv(csv_path, index=False, float_format="%.17g")
    records = pa.Table.from_pandas(table, preserve_index=False)
    schema_metadata = (records.schema.metadata or {}) | {
        b"thermodensity:run": encode_json(dict(metadata)).encode()
    }
    pq.write_table(records.replace_schema_metadata(schema_metadata), parquet_path)  # type: ignore[no-untyped-call]
