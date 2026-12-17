"""Open persisted density outputs and reconstruct requests without invoking providers."""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any

import numpy as np

from thermodensity.compute.cache import GridCache
from thermodensity.compute.grid_runner import assemble_field
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.operation import checkpoint
from thermodensity.core.result import field_outputs, result_hash
from thermodensity.core.schemas import (
    DensityField,
    DriverInterpolation,
    DriverMode,
    DriverProvenance,
    DriverTrace,
    ManualCSVSource,
    ProvenanceStatus,
    QualityPolicy,
    SimulationRequest,
    SourceRecord,
    utc_array,
)
from thermodensity.core.workspace_lock import database_root, workspace_lock
from thermodensity.core.workspace_paths import WorkspacePaths
from thermodensity.data.repositories.model_runs import ModelRunRepository
from thermodensity.data.types import parse_utc
from thermodensity.models.base import ResolvedDrivers, driver_traces
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.services.manual_drivers import load_manual_drivers
from thermodensity.services.manual_preview import reload_csv
from thermodensity.services.model_service import ModelService


def _source_record(source: dict[str, Any]) -> SourceRecord:
    last_success = source.get("last_success_at_utc")
    cls = ManualCSVSource if source.get("product_id") == "manual-csv" else SourceRecord
    return cls(
        **{
            **source,
            "quality_flags": tuple(source["quality_flags"]),
            "source_time_tags": tuple(parse_utc(tag) for tag in source["source_time_tags"]),
            "observation_revision_ids": tuple(source["observation_revision_ids"]),
            "affected_time_windows": tuple(source.get("affected_time_windows", ())),
            "last_success_at_utc": parse_utc(last_success) if last_success else None,
        }
    )


def request_from_run(run: dict[str, Any]) -> GridRequest:
    data = run["request"]
    if not data or "grid" not in data:
        raise ValueError("此记录没有可用的网格文件。旧版时序或剖面未保存数值，请查看运行详情。")
    grid = GlobalGrid(data["grid"]["resolution_deg"])
    if grid.description() != data["grid"]:
        raise ValueError("历史网格定义与当前支持的网格不一致")
    return GridRequest(
        data["model"],
        data["time_utc"],
        data["altitude_km"],
        grid,
        driver_mode=data["driver_mode"],
        quality_policy=QualityPolicy(**data["quality_policy"]),
        driver_interpolation=data.get("driver_interpolation", DriverInterpolation.STEP),
        synchronize=data["synchronize"],
        chunk_size=data["chunk_size"],
        model_options=data["model_options"],
    )


def _drivers(run: dict[str, Any]) -> ResolvedDrivers:
    sources = tuple(
        DriverProvenance(
            item["parameter"],
            item["unit"],
            utc_array(item["driver_time_tags"]),
            tuple(_source_record(source) for source in item["source_records"]),
            item["method"],
        )
        for item in run["inputs"]
    )
    return ResolvedDrivers(
        {
            item["parameter"]: np.asarray(item["actual_driver_values"], dtype=float)
            for item in run["inputs"]
        },
        DriverMode(run["driver_mode"]),
        run["provider_id"],
        sources,
        ProvenanceStatus(run["provenance_status"]),
    )


@dataclass(frozen=True)
class SampleGroup:
    fields: tuple[DensityField, ...]
    records: tuple[dict[str, Any], ...]
    drivers: tuple[DriverTrace, ...]


@dataclass(frozen=True)
class StoredSamples:
    """Numeric results verified at startup, bound to their original workspace."""

    fields: tuple[DensityField, ...]
    input_hashes: tuple[str, ...]
    history: "HistoryService"

    def load(self) -> SampleGroup:
        fields = []
        records = []
        traces: list[DriverTrace] = []
        for field, input_hash in zip(self.fields, self.input_hashes, strict=True):
            checkpoint()
            run = self.history.details(str(field.run_id))
            if run["input_hash"] != input_hash or run["result_hash"] != result_hash(field):
                raise ValueError(f"运行 {field.run_id} 输入或数值校验失败")
            drivers = _drivers(run)
            fields.append(
                replace(
                    field,
                    driver_metadata=drivers.provenance,
                    provenance_status=drivers.provenance_status,
                )
            )
            records.append(run)
            traces.extend(driver_traces(field.model_id, field.request, drivers))
        return SampleGroup(tuple(fields), tuple(records), tuple(traces))


class HistoryService:
    def __init__(
        self, repository: ModelRunRepository, cache: GridCache, models: ModelService | None = None
    ) -> None:
        self.repository = repository
        self.cache = cache
        self.models = models

    def list_runs(
        self,
        *,
        model: str | None = None,
        task: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        return self.repository.list_runs(model=model, task=task, limit=limit, offset=offset)

    def reference_metadata(self, run_id: str) -> dict[str, Any] | None:
        return self.repository.reference_metadata(run_id)

    def details(self, run_id: str) -> dict[str, Any]:
        row = self.repository.get(run_id)
        if row is None:
            raise ValueError(f"找不到运行 {run_id}")
        return row

    def save_group(
        self,
        kind: str,
        group_id: str,
        created_at: datetime,
        fields: Sequence[DensityField],
        section: dict[str, Any] | None,
    ) -> None:
        rows = []
        for position, field in enumerate(fields):
            outputs = None
            if kind != "grid":
                stream = BytesIO()
                np.savez_compressed(stream, **field_outputs(field))
                outputs = stream.getvalue()
            rows.append(
                (
                    field.run_id,
                    group_id,
                    kind,
                    created_at,
                    position,
                    json.dumps(section) if section else None,
                    outputs,
                )
            )
        self.repository.save_group(rows)

    def groups(self, limit: int, run_id: str | None = None) -> list[dict[str, Any]]:
        return self.repository.result_groups(limit, run_id)

    def stored_samples(self, ids: Sequence[str]) -> StoredSamples:
        outputs = [self._sample_output(run_id) for run_id in ids]
        return StoredSamples(
            tuple(field for field, _ in outputs), tuple(key for _, key in outputs), self
        )

    def _sample_output(self, run_id: str) -> tuple[DensityField, str]:
        """Validate a series or section before listing it, without loading drivers."""
        run = self.repository.sample_output(run_id)
        data = run["request"]
        request = SimulationRequest(
            model=data["model"],
            time=data["time_utc"],
            altitude_km=data["altitude_km"],
            latitude=data["latitude_deg"],
            longitude=data["longitude_deg"],
            driver_mode=data["driver_mode"],
            quality_policy=QualityPolicy(**data["quality_policy"]),
            driver_interpolation=data["driver_interpolation"],
            synchronize=data["synchronize"],
            chunk_size=data["chunk_size"],
            model_options=data["model_options"],
        )
        with np.load(BytesIO(run["outputs"]), allow_pickle=False) as arrays:
            field = assemble_field(request, run["model_version"], dict(arrays), None)
        if result_hash(field) != run["result_hash"]:
            raise ValueError(f"运行 {run_id} 数值校验失败")
        field = replace(field, run_id=run_id, calculation_metadata=run["calculation_metadata"])
        return field, run["input_hash"]

    def open_result(self, run_id: str) -> DensityField:
        return self.open_grid(run_id)[0]

    def open_grid(self, run_id: str) -> tuple[DensityField, dict[str, Any]]:
        with workspace_lock(database_root(self.repository.database_path)):
            run = self.details(run_id)
            request = request_from_run(run)
            key = run["cache_key"]
            if run["status"] not in {"success", "cache_hit"} or not key:
                raise ValueError(f"运行状态为 {run['status']}，没有完整网格")
            if not re.fullmatch(r"[0-9a-f]{64}", key):
                raise ValueError("运行缓存键校验失败")
            path = Path(run["output_path"])
            if run.get("output_availability") == "missing":
                raise ValueError(
                    f"原结果制品已丢失且字节无法恢复：{path}；可打开后续重算结果或从旧备份恢复"
                )
            if not path.is_file():
                raise ValueError(f"结果缓存缺失或已移动，请恢复到 {path} 或重新运行")
            drivers = _drivers(run)
            entry = self.cache.load(
                key,
                request,
                run["model_version"],
                drivers,
                run_id,
                artifact_path=path,
            )
            if (
                entry is None
                or entry.sha256 != run["output_sha256"]
                or entry.result_hash != run["result_hash"]
                or entry.owner_id != str(run["cached_from_run_id"] or run_id)
            ):
                raise ValueError(f"结果缓存校验失败，请恢复原文件或重新运行：{path}")
            field = replace(
                entry.field, run_id=run_id, calculation_metadata=run["calculation_metadata"]
            )
            return field, run

    def prepare_rerun(
        self, run_ids: Sequence[str]
    ) -> tuple[list[GridRequest], dict[str, dict[str, ManualValue]], dict[str, str]]:
        requests = []
        manual = {}
        parents = {}
        for run_id in run_ids:
            run = self.details(run_id)
            request = request_from_run(run)
            # A different memory budget changes the allocation of Dropout draws.
            # Pin the recorded limit for reruns only, preserving the archived request.
            if request.model == "tmd_resnet" and "batch_rows" not in request.model_options:
                rows = (run.get("calculation_metadata") or {}).get("max_batch_rows")
                if rows is not None:
                    request = replace(
                        request, model_options={**request.model_options, "batch_rows": str(rows)}
                    )
            requests.append(request)
            parents[request.model] = run_id
            if request.driver_mode == DriverMode.MANUAL:
                manual[request.model] = self._reload_manual(run, request.model)
        return requests, manual, parents

    def _reload_manual(self, run: dict[str, Any], model: str) -> dict[str, ManualValue]:
        source = run["request"].get("manual_source")
        if not source:
            source = next(
                (
                    {"path": item["source_file"], "sha256": item["file_hash"]}
                    for driver in run["inputs"]
                    for item in driver["source_records"]
                    if item["product_id"] == "manual-json"
                ),
                {},
            )
        if not source.get("path") or not source.get("sha256"):
            raise ValueError("旧版 Manual 运行未记录可校验的文件，请在模拟页重新导入")
        path = WorkspacePaths.open(database_root(self.repository.database_path)).local(
            source["path"]
        )
        if not path.is_file():
            raise ValueError(f"Manual 驱动文件缺失或已移动：{path}")
        if source.get("format") == "csv-v1":
            if self.models is None:
                raise ValueError("重读 CSV 需要当前模型注册表")
            return reload_csv(
                self.models,
                request_from_run(run),
                database_root(self.repository.database_path).resolve(),
                source,
            )
        items = load_manual_drivers(path).get(model, {})
        if not items or any(value.source.file_hash != source["sha256"] for value in items.values()):
            raise ValueError(f"Manual 驱动文件校验失败：{path}")
        return items
