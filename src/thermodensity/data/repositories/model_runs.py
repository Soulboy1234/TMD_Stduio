"""Persist complete or failed invocations in the existing model history tables."""

import json
import logging
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

from thermodensity.core.exceptions import StorageError
from thermodensity.core.files import file_sha256
from thermodensity.core.grid import GlobalGrid
from thermodensity.core.result import encode_json, result_hash
from thermodensity.core.schemas import DensityField, ManualCSVSource, SimulationRequest
from thermodensity.core.workspace_lock import database_root
from thermodensity.core.workspace_paths import WorkspacePaths
from thermodensity.data.database.schema import connect, transaction
from thermodensity.data.repositories.section_storage import (
    driver_json,
    expand_section,
    section_request,
)
from thermodensity.models.base import ModelMetadata, ResolvedDrivers


@dataclass(frozen=True)
class GridRunRecord:
    grid: GlobalGrid
    task_id: str
    status: str
    cache_key: str | None = None
    cached_from_run_id: str | None = None
    output_path: Path | None = None
    output_sha256: str | None = None
    rerun_of: str | None = None
    manual_source: Mapping[str, str | None] | None = None


@dataclass(frozen=True)
class RunArtifact:
    path: Path
    format: str
    sha256: str


def _recover_bundle(bundle: Path, files: list[tuple[Path, str]], root: Path) -> None:
    """Only publish a registered, intact export. Never replace a conflicting target."""
    target = bundle / "summary.json"
    pending = bundle / "summary.json.pending"
    if not any(path == target for path, _ in files):
        return
    if any(part.is_symlink() for part in pending.parents if part.is_relative_to(root)):
        return
    if pending.is_symlink() or not pending.is_file() or target.is_symlink() or target.exists():
        return
    for path, digest in files:
        original = pending if path == target else path
        if original.is_symlink() or not original.is_file() or file_sha256(original) != digest:
            raise ValueError(f"export file missing, unsafe or damaged: {path.name}")
    # A partially registered summary must not publish a bundle with unchecked files.
    summary = json.loads(pending.read_text("utf-8"))
    expected = {(path.name, digest) for path, digest in files if path != target}
    declared = {(item["path"], item["sha256"]) for item in summary["files"]}
    if not expected or expected != declared:
        raise ValueError("export summary and registered files disagree")
    pending.rename(target)


def _input_hash(
    parameters: dict[str, Any],
    model_version: str,
    package_version: str | None,
    git_commit: str | None,
    inputs: list[list[Any]],
    cache_key: str | None,
) -> str:
    signature = [parameters, model_version, package_version, git_commit, inputs, cache_key]
    return sha256(encode_json(signature).encode()).hexdigest()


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
        grid_run: GridRunRecord | None = None,
        calculation_metadata: dict[str, Any] | None = None,
    ) -> None:
        parameters = {
            "model": request.model,
            "time_utc": request.time_utc.tolist(),
            "altitude_km": request.altitude_km.tolist(),
            "latitude_deg": request.latitude_deg.tolist(),
            "longitude_deg": request.longitude_deg.tolist(),
            "driver_mode": request.driver_mode,
            "driver_interpolation": request.driver_interpolation,
            "quality_policy": asdict(request.quality_policy),
            "synchronize": request.synchronize,
            "chunk_size": request.chunk_size,
            "model_options": dict(request.model_options),
        }
        if grid_run:
            del parameters["latitude_deg"], parameters["longitude_deg"]
            parameters["grid"] = grid_run.grid.description()
            if grid_run.manual_source:
                parameters["manual_source"] = dict(grid_run.manual_source)
        stored = parameters if grid_run else section_request(request, parameters)
        input_rows: list[list[Any]] = []
        input_signature = []
        if drivers is not None:
            for trace in sorted(drivers.provenance, key=lambda item: item.parameter):
                values = drivers.values[trace.parameter]
                source = trace.sources[0]
                if isinstance(source, ManualCSVSource):
                    stored["manual_source"] = source.reference()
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
                        driver_json(
                            stored, trace.parameter, "actual_driver_values", values, actual
                        ),
                        driver_json(
                            stored, trace.parameter, "driver_time_tags", trace.time_tags, time_tags
                        ),
                        encode_json(sources),
                        trace.method,
                    ]
                )
                input_signature.append([trace.parameter, trace.unit, actual, time_tags])
        if grid_run:
            if grid_run.rerun_of:
                parameters["rerun_of"] = grid_run.rerun_of
                original = self.get(grid_run.rerun_of)
                previous = (
                    [
                        (
                            item["parameter"],
                            item["unit"],
                            item["actual_driver_values"],
                            item["driver_time_tags"],
                            item["source_records"],
                            item["method"],
                        )
                        for item in original["inputs"]
                    ]
                    if original
                    else []
                )
                current = [
                    (
                        row[1],
                        row[4],
                        json.loads(row[10]),
                        json.loads(row[11]),
                        json.loads(row[12]),
                        row[13],
                    )
                    for row in input_rows
                ]
                parameters["driver_revision_changed"] = (
                    current != previous if previous and drivers else None
                )
        input_hash = _input_hash(
            parameters,
            model.model_version,
            model.package_version,
            git_commit,
            input_signature,
            grid_run.cache_key if grid_run else None,
        )

        with transaction(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO model_runs (
                    run_id, model_id, model_name, model_version, package_version, git_commit,
                    time_utc, altitude_km, driver_mode, provider_id, provenance_status,
                    started_at_utc, request, input_hash, result_hash, calculation_metadata,
                    runtime_seconds, status, error_message, grid_resolution_deg, task_id,
                    cache_key, cached_from_run_id, output_path, output_sha256
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    encode_json(stored),
                    input_hash,
                    result_hash(result) if result else None,
                    encode_json(dict(result.calculation_metadata))
                    if result
                    else encode_json(calculation_metadata)
                    if calculation_metadata
                    else None,
                    runtime_seconds,
                    grid_run.status if grid_run else "success" if result else "failed",
                    error,
                    grid_run.grid.resolution_deg if grid_run else None,
                    grid_run.task_id if grid_run else None,
                    grid_run.cache_key if grid_run else None,
                    grid_run.cached_from_run_id if grid_run else None,
                    str(grid_run.output_path) if grid_run and grid_run.output_path else None,
                    grid_run.output_sha256 if grid_run else None,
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

    def add_artifacts(self, artifacts: dict[str, list[RunArtifact]]) -> None:
        with transaction(self.database_path) as connection:
            connection.executemany(
                "INSERT INTO model_run_artifacts VALUES (?, ?, ?, ?)",
                [
                    (run_id, str(artifact.path), artifact.format, artifact.sha256)
                    for run_id, entries in artifacts.items()
                    for artifact in entries
                ],
            )

    def export_registered(self, path: Path) -> bool:
        with connect(self.database_path) as connection:
            return (
                connection.execute(
                    "SELECT 1 FROM model_run_artifacts WHERE path = ? LIMIT 1", [str(path)]
                ).fetchone()
                is not None
            )

    def recover_exports(self, directory: Path, *, paths: WorkspacePaths | None = None) -> None:
        """Follow registered workspace paths, including nested and relocated exports."""
        if directory.is_symlink() or not directory.is_dir():
            return
        paths = paths or WorkspacePaths.open(database_root(self.database_path))
        if directory.resolve() != paths.root / "exports":
            return
        logger = logging.getLogger(__name__)
        bundles: dict[Path, list[tuple[Path, str]]] = {}
        with connect(self.database_path) as connection:
            rows = connection.execute("SELECT DISTINCT path, sha256 FROM model_run_artifacts")
            for name, digest in rows.fetchall():
                try:
                    relative = paths.relative(name)
                except StorageError as error:
                    logger.warning("Invalid export path retained: %s", error)
                    continue
                if relative is None or relative.parts[0] != "exports":
                    continue
                path = paths.root / relative
                if path.parent.name.startswith("grid-"):
                    bundles.setdefault(path.parent, []).append((path, digest))
            for bundle, files in bundles.items():
                try:
                    _recover_bundle(bundle, files, paths.root)
                except (OSError, ValueError, KeyError, TypeError) as error:
                    logger.warning("Unpublished grid export retained at %s: %s", bundle, error)

    def cache_origin(self, run_id: str) -> tuple[str, str, str] | None:
        with connect(self.database_path) as connection:
            row = connection.execute(
                """
                SELECT cache_key, result_hash, output_sha256
                FROM model_runs WHERE run_id = ? AND status = 'success'
                """,
                [run_id],
            ).fetchone()
        return (str(row[0]), str(row[1]), str(row[2])) if row else None

    def mark_missing_outputs(self, cache_key: str) -> tuple[str, ...]:
        """Record unavailable immutable artifacts without rewriting their identity."""
        with connect(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT run_id, output_path FROM model_runs
                WHERE cache_key = ? AND output_path IS NOT NULL
                  AND status IN ('success', 'cache_hit')
                  AND output_availability = 'available'
                """,
                [cache_key],
            ).fetchall()
        paths = WorkspacePaths.open(database_root(self.database_path))
        missing = tuple(str(run_id) for run_id, path in rows if not paths.local(path).is_file())
        if missing:
            with transaction(self.database_path) as connection:
                connection.executemany(
                    """
                    UPDATE model_runs
                    SET output_availability = 'missing',
                        output_missing_at_utc = current_timestamp,
                        output_missing_reason = 'Recorded artifact was absent before recomputation'
                    WHERE run_id = ? AND output_availability = 'available'
                    """,
                    [(run_id,) for run_id in missing],
                )
        return missing

    def list_runs(
        self,
        *,
        model: str | None = None,
        task: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        with connect(self.database_path) as connection:
            query = connection.execute(
                """
                SELECT run_id, task_id, model_id, model_name, time_utc, altitude_km, driver_mode,
                       d.group_id, d.kind AS result_kind,
                       json_extract_string(d.section_info, '$.axis') AS axis,
                       status, started_at_utc, error_message, grid_resolution_deg,
                       coalesce(json_extract_string(calculation_metadata, '$.warnings[*]'), [])
                           AS warnings
                FROM model_runs LEFT JOIN density_results d USING (run_id)
                WHERE (? IS NULL OR model_id = ?) AND (? IS NULL OR task_id = ?::UUID)
                  AND NOT EXISTS (SELECT 1 FROM result_trash t
                                  WHERE t.kind='model' AND t.run_id=model_runs.run_id)
                  AND NOT EXISTS (SELECT 1 FROM result_purges p
                                  WHERE p.kind='model' AND p.run_id=model_runs.run_id)
                ORDER BY started_at_utc DESC, run_id DESC LIMIT ? OFFSET ?
                """,
                [model, model, task, task, limit, offset],
            )
            fields = [column[0] for column in query.description]
            return [dict(zip(fields, row, strict=True)) for row in query.fetchall()]

    def reference_metadata(self, run_id: str) -> dict[str, Any] | None:
        """Read the paired execution signature without materializing per-point drivers."""
        with connect(self.database_path) as connection:
            query = connection.execute(
                """
                SELECT model_id, model_version, status, driver_mode, calculation_metadata
                FROM model_runs m WHERE run_id = TRY_CAST(? AS UUID)
                AND NOT EXISTS (
                    SELECT 1 FROM result_purges p WHERE p.kind='model' AND p.run_id=m.run_id
                )
                """,
                [run_id],
            )
            row = query.fetchone()
            if row is None:
                return None
            record = dict(zip((column[0] for column in query.description), row, strict=True))
        if record["calculation_metadata"] is not None:
            record["calculation_metadata"] = json.loads(record["calculation_metadata"])
        return record

    def get(self, run_id: str) -> dict[str, Any] | None:
        with connect(self.database_path) as connection:
            query = connection.execute(
                "SELECT * FROM model_runs WHERE run_id = ? AND NOT EXISTS "
                "(SELECT 1 FROM result_purges p WHERE p.kind='model' "
                "AND p.run_id=model_runs.run_id)",
                [run_id],
            )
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
            record["artifacts"] = [
                {"path": path, "format": format_name, "sha256": digest}
                for path, format_name, digest in connection.execute(
                    "SELECT path, format, sha256 FROM model_run_artifacts "
                    "WHERE run_id = ? ORDER BY path",
                    [run_id],
                ).fetchall()
            ]
        paths = WorkspacePaths.open(database_root(self.database_path))
        if record["output_path"] is not None:
            record["output_path"] = str(paths.local(record["output_path"]))
        for artifact in record["artifacts"]:
            artifact["path"] = str(paths.local(artifact["path"]))
        for key in ("request", "calculation_metadata"):
            if record[key] is not None:
                record[key] = json.loads(record[key])
        for item in inputs:
            for key in ("actual_driver_values", "driver_time_tags", "source_records"):
                if item[key] is not None:
                    item[key] = json.loads(item[key])
        if record["request"] and "section_broadcast" in record["request"]:
            expand_section(record["request"], inputs)
            signature = [
                [
                    item["parameter"],
                    item["unit"],
                    item["actual_driver_values"],
                    item["driver_time_tags"],
                ]
                for item in inputs
            ]
            if record["input_hash"] != _input_hash(
                record["request"],
                record["model_version"],
                record["package_version"],
                record["git_commit"],
                signature,
                None,
            ):
                raise ValueError(f"运行 {run_id} 剖面历史输入校验失败")
        record["inputs"] = inputs
        return record

    def save_group(self, rows: list[tuple[Any, ...]]) -> None:
        with transaction(self.database_path) as connection:
            connection.executemany("INSERT INTO density_results VALUES (?, ?, ?, ?, ?, ?, ?)", rows)

    def result_groups(self, limit: int, run_id: str | None = None) -> list[dict[str, Any]]:
        with connect(self.database_path) as connection:
            query = connection.execute(
                """
                SELECT group_id, d.kind, created_at, any_value(section_info) AS section_info,
                       list(d.run_id::VARCHAR ORDER BY ordinal) AS ids
                FROM density_results d
                LEFT JOIN result_trash t ON t.kind='model' AND t.run_id=d.run_id
                WHERE (? IS NULL OR group_id IN
                       (SELECT group_id FROM density_results WHERE run_id=?))
                GROUP BY group_id, d.kind, created_at
                HAVING count(t.run_id)=0
                QUALIFY row_number() OVER (PARTITION BY d.kind
                                           ORDER BY created_at DESC, group_id) <= ?
                ORDER BY created_at DESC, group_id
            """,
                [run_id, run_id, limit],
            )
            columns = [c[0] for c in query.description]
            return [dict(zip(columns, row, strict=True)) for row in query.fetchall()]

    def sample_output(self, run_id: str) -> dict[str, Any]:
        """Fetch saved numeric results without the per-point driver JSON."""
        with connect(self.database_path) as connection:
            query = connection.execute(
                """
                SELECT m.request, m.model_version, m.calculation_metadata,
                       m.input_hash, m.result_hash, d.outputs
                FROM model_runs m JOIN density_results d USING (run_id)
                WHERE m.run_id=? AND d.kind IN ('series', 'section')
                  AND NOT EXISTS (SELECT 1 FROM result_purges p
                                  WHERE p.kind='model' AND p.run_id=m.run_id)
                """,
                [run_id],
            )
            row = query.fetchone()
            if not row or row[-1] is None:
                raise ValueError("未保存此运行的数值结果")
            record = dict(zip((c[0] for c in query.description), row, strict=True))
        for key in ("request", "calculation_metadata"):
            record[key] = json.loads(record[key])
        expand_section(record["request"])
        return record
