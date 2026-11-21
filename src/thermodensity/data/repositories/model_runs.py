"""Persist complete or failed invocations in the existing model history tables."""

import json
from dataclasses import asdict
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

from thermodensity.core.schemas import DensityField, SimulationRequest
from thermodensity.data.database.schema import connect, transaction
from thermodensity.models.base import ModelMetadata, ResolvedDrivers


def _json(value: Any) -> str:
    def convert(item: Any) -> str:
        if isinstance(item, datetime):
            return item.isoformat()
        raise TypeError(f"Cannot record {type(item).__name__} in model history")

    return json.dumps(value, default=convert, sort_keys=True, allow_nan=False)


class ModelRunRepository:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path

    def record(
        self,
        run_id: str,
        request: SimulationRequest,
        model: ModelMetadata,
        *,
        drivers: ResolvedDrivers | None,
        result: DensityField | None,
        git_commit: str | None,
        started: datetime,
        runtime_seconds: float,
        error: str | None = None,
    ) -> None:
        parameters = {
            "model": request.model,
            "time_utc": request.time_utc.tolist(),
            "altitude_km": request.altitude_km.tolist(),
            "latitude_deg": request.latitude_deg.tolist(),
            "longitude_deg": request.longitude_deg.tolist(),
            "driver_mode": request.driver_mode,
            "quality_policy": asdict(request.quality_policy),
            "synchronize": request.synchronize,
            "chunk_size": request.chunk_size,
            "model_options": dict(request.model_options),
        }
        input_rows: list[list[Any]] = []
        input_signature = []
        if drivers is not None:
            for trace in sorted(drivers.provenance, key=lambda item: item.parameter):
                values = drivers.values[trace.parameter]
                source = trace.sources[0]
                sources = [asdict(item) for item in trace.sources]
                flags = {flag for item in trace.sources for flag in item.quality_flags}
                levels = flags & {"definitive", "provisional", "quicklook", "unknown"}
                time_tags = trace.time_tags.tolist()
                actual = values.tolist()
                input_rows.append(
                    [
                        run_id,
                        trace.parameter,
                        trace.time_tags.flat[0],
                        float(values.item()) if values.ndim == 0 else None,
                        trace.unit,
                        source.data_source,
                        source.product_id,
                        source.source_version,
                        ",".join(sorted(flags)),
                        ",".join(sorted(levels)) or "unknown",
                        _json(actual),
                        _json(time_tags),
                        _json(sources),
                        trace.method,
                    ]
                )
                input_signature.append([trace.parameter, trace.unit, actual, time_tags])
        result_hash = None
        if result is not None:
            import numpy as np

            digest = sha256()
            outputs = {"density": result.density_kg_m3, "temperature": result.temperature_k}
            outputs["exospheric_temperature"] = result.exospheric_temperature_k
            outputs.update(result.species_number_density)
            for name, output in sorted(outputs.items()):
                if output is not None:
                    digest.update(_json([name, request.shape]).encode())
                    digest.update(np.asarray(output, dtype="<f8").tobytes())
            result_hash = digest.hexdigest()
        input_hash = sha256(
            _json(
                [
                    parameters,
                    model.model_version,
                    model.package_version,
                    git_commit,
                    input_signature,
                ]
            ).encode()
        ).hexdigest()

        with transaction(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO model_runs (
                    run_id, model_id, model_name, model_version, package_version, git_commit,
                    time_utc, altitude_km, driver_mode, provider_id, provenance_status,
                    started_at_utc, request, input_hash, result_hash, calculation_metadata,
                    runtime_seconds, status, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    run_id,
                    model.model_id,
                    model.model_name,
                    model.model_version,
                    model.package_version,
                    git_commit,
                    request.time_utc.flat[0],
                    float(request.altitude_km.flat[0]),
                    request.driver_mode,
                    drivers.provider_id if drivers else None,
                    drivers.provenance_status if drivers else "unknown",
                    started,
                    _json(parameters),
                    input_hash,
                    result_hash,
                    _json(dict(result.calculation_metadata)) if result else None,
                    runtime_seconds,
                    "success" if result else "failed",
                    error,
                ],
            )
            if input_rows:
                connection.executemany(
                    """
                    INSERT INTO model_run_inputs (
                        run_id, parameter, time_utc, value, unit, source, product_id,
                        version_code, quality_flag, processing_level, actual_driver_values,
                        driver_time_tags, source_records, method
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    input_rows,
                )

    def get(self, run_id: str) -> dict[str, Any] | None:
        with connect(self.database_path) as connection:
            query = connection.execute("SELECT * FROM model_runs WHERE run_id = ?", [run_id])
            row = query.fetchone()
            if row is None:
                return None
            record = dict(zip((column[0] for column in query.description), row, strict=True))
            query = connection.execute(
                "SELECT * FROM model_run_inputs WHERE run_id = ? ORDER BY parameter, time_utc",
                [run_id],
            )
            columns = [column[0] for column in query.description]
            inputs = [dict(zip(columns, item, strict=True)) for item in query.fetchall()]
        for key in ("request", "calculation_metadata"):
            if record[key] is not None:
                record[key] = json.loads(record[key])
        for item in inputs:
            for key in ("actual_driver_values", "driver_time_tags", "source_records"):
                if item[key] is not None:
                    item[key] = json.loads(item[key])
        record["inputs"] = inputs
        return record
