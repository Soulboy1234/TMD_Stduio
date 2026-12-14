"""Validate persisted grid results and publish complete scientific export bundles."""

import json
import re
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from shutil import rmtree
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4

import numpy as np

from thermodensity.compute.comparison import compare_fields
from thermodensity.core.files import file_sha256
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.operation import checkpoint
from thermodensity.core.result import encode_json, result_hash
from thermodensity.core.schemas import DensityField
from thermodensity.core.workspace_lock import database_root, workspace_lock
from thermodensity.data.repositories.model_runs import ModelRunRepository, RunArtifact
from thermodensity.export.netcdf import FILE_SCHEMA_VERSION, write_comparison_netcdf, write_netcdf
from thermodensity.export.tables import write_table
from thermodensity.visualization.density_map import (
    MAP_COLORMAP,
    ColorLimits,
    Projection,
    Scale,
    write_png,
)


def _stats(field: DensityField) -> dict[str, float]:
    data = field.density_kg_m3
    return {
        "minimum": float(np.min(data)),
        "maximum": float(np.max(data)),
        "mean": float(np.mean(data)),
        "median": float(np.median(data)),
    }


class GridExportService:
    def __init__(self, history: ModelRunRepository) -> None:
        self.history = history

    def _checked_run(self, field: DensityField) -> tuple[GridRequest, dict[str, Any]]:
        if field.run_id is None:
            raise ValueError("Export requires a recorded grid run")
        run = self.history.get(field.run_id)
        if (
            run is None
            or run["status"] not in {"success", "cache_hit"}
            or run["grid_resolution_deg"] is None
            or run["result_hash"] != result_hash(field)
            or run["model_id"] != field.model_id
            or run["model_version"] != field.model_version
        ):
            raise ValueError(f"Result does not match a completed grid run: {field.run_id}")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", field.model_id):
            raise ValueError("Model ID cannot be used as a safe export filename")
        grid = GlobalGrid(int(run["grid_resolution_deg"]))
        request = GridRequest(
            field.model_id,
            run["time_utc"],
            run["altitude_km"],
            grid,
            driver_mode=run["driver_mode"],
        )
        if (
            not np.all(field.time_utc == request.time_utc)
            or not np.all(field.altitude_km == request.altitude_km)
            or not np.array_equal(
                field.latitude_deg, np.broadcast_to(grid.latitude[:, None], grid.shape)
            )
            or not np.array_equal(
                field.longitude_deg, np.broadcast_to(grid.longitude[None, :], grid.shape)
            )
        ):
            raise ValueError(f"Result coordinates do not match run {field.run_id}")
        sources = [source for item in run["inputs"] for source in item["source_records"]]
        metadata = {
            **run["calculation_metadata"],
            **{
                key: value
                for key, value in run.items()
                if key not in ("artifacts", "calculation_metadata")
            },
            "quality_flags": sorted(
                {flag for source in sources for flag in source["quality_flags"]}
            ),
            "driver_sources": sorted({source["data_source"] for source in sources}),
            "density_statistics_kg_m3": _stats(field),
            "schema_version": FILE_SCHEMA_VERSION,
        }
        return request, metadata

    def export(
        self,
        fields: Sequence[DensityField],
        output_root: Path,
        *,
        scale: Scale = "log10",
        projection: Projection = "plate_carree",
        color_limits: ColorLimits | None = None,
        progress: Callable[[str], None] | None = None,
        before_publish: Callable[[], None] | None = None,
    ) -> Path:
        with workspace_lock(database_root(self.history.database_path), waiting=checkpoint):
            checkpoint()
            if not fields or len({field.model_id for field in fields}) != len(fields):
                raise ValueError("Export requires at least one distinct grid model")
            jobs = [self._checked_run(field) for field in fields]
            differences = compare_fields(fields[0], fields[1]) if len(fields) == 2 else ()
            destination = output_root.expanduser().resolve()
            destination.mkdir(parents=True, exist_ok=True)
            bundle = destination / f"grid-{uuid4()}"
            runs = [job[1] for job in jobs]
            summary: dict[str, Any] = {
                "schema_version": FILE_SCHEMA_VERSION,
                "created_at_utc": datetime.now(UTC),
                "runs": runs,
                "comparisons": [],
                "scale": scale,
                "colormap": MAP_COLORMAP,
                "projection": projection,
                "color_limits": color_limits,
            }
            artifacts: dict[str, list[RunArtifact]] = {str(field.run_id): [] for field in fields}
            files: list[dict[str, Any]] = []
            warnings: set[str] = set()

            with TemporaryDirectory(prefix=".thermodensity-export-", dir=destination) as directory:
                stage = Path(directory)
                payload = stage / "bundle"
                payload.mkdir()

                def register(
                    path: Path,
                    format_name: str,
                    owners: Sequence[DensityField],
                    *,
                    name: str | None = None,
                ) -> None:
                    checkpoint()
                    checksum = file_sha256(path)
                    name = name or path.name
                    artifact = RunArtifact(bundle / name, format_name, checksum)
                    ids = [str(field.run_id) for field in owners]
                    for run_id in ids:
                        artifacts[run_id].append(artifact)
                    files.append(
                        {
                            "path": name,
                            "format": format_name,
                            "sha256": checksum,
                            "run_ids": ids,
                        }
                    )

                for field, (request, metadata) in zip(fields, jobs, strict=True):
                    name = field.model_id
                    if progress:
                        progress(f"导出 {name} 的科学数据与地图")
                    nc, csv, parquet, png = (
                        payload / f"{name}.{ext}" for ext in ("nc", "csv", "parquet", "png")
                    )
                    checkpoint()
                    write_netcdf(nc, request, field, metadata)
                    checkpoint()
                    write_table(csv, parquet, request, field, metadata)
                    checkpoint()
                    warnings.update(
                        write_png(
                            png,
                            request,
                            [field],
                            metadata,
                            scale=scale,
                            projection=projection,
                            color_limits=color_limits,
                        )
                    )
                    for path, format_name in (
                        (nc, "netcdf"),
                        (csv, "csv"),
                        (parquet, "parquet"),
                        (png, "png"),
                    ):
                        register(path, format_name, [field])

                if differences:
                    if progress:
                        progress("导出双模型并列图与差异文件")
                    reference = jobs[0][0]
                    path = payload / "comparison.nc"
                    write_comparison_netcdf(path, reference, differences, runs)
                    register(path, "netcdf", fields)
                    comparison_meta = {
                        "runs": runs,
                        "model_a": fields[0].model_id,
                        "model_b": fields[1].model_id,
                    }
                    paired = payload / "paired.png"
                    warnings.update(
                        write_png(
                            paired,
                            reference,
                            fields,
                            comparison_meta,
                            scale=scale,
                            projection=projection,
                            color_limits=color_limits,
                        )
                    )
                    register(paired, "png", fields)
                    for item in differences:
                        properties = {
                            "name": item.name,
                            "formula": item.formula,
                            "unit": item.unit,
                            "masked_count": item.masked_count,
                            "mask_reasons": item.invalid,
                        }
                        summary["comparisons"].append(properties)
                        path = payload / f"{item.name}.png"
                        warnings.update(
                            write_png(
                                path,
                                reference,
                                fields,
                                comparison_meta | properties,
                                projection=projection,
                                difference=item,
                            )
                        )
                        register(path, "png", fields)

                summary["map_warnings"] = sorted(warnings)
                summary["files"] = files
                path = payload / "summary.json.pending"
                path.write_text(
                    json.dumps(json.loads(encode_json(summary)), indent=2) + "\n", encoding="utf-8"
                )
                register(path, "json", fields, name="summary.json")
                if progress:
                    progress("发布导出目录并登记 SHA-256")
                checkpoint()
                if before_publish is not None:
                    before_publish()
                payload.rename(bundle)
                try:
                    self.history.add_artifacts(artifacts)
                except BaseException:
                    if not self.history.export_registered(bundle / "summary.json"):
                        rmtree(bundle)
                    raise
                (bundle / path.name).rename(bundle / "summary.json")
            return bundle
