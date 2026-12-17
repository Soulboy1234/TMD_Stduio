"""Prepare CSV bindings or validate a legacy Manual JSON document before a run."""

import json
from collections.abc import Sequence
from pathlib import Path
from threading import Event
from typing import Any

import numpy as np

from thermodensity.core.exceptions import DriverError, ThermoDensityError
from thermodensity.core.files import file_sha256
from thermodensity.core.grid import GridRequest
from thermodensity.core.schemas import DriverMode
from thermodensity.core.section import SectionTimeSeriesRequest
from thermodensity.core.time_series import PointTimeSeriesRequest
from thermodensity.models.base import driver_traces
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.orbit.time_system import utc
from thermodensity.services.manual_csv import check_cancelled, headings, layout, stamp
from thermodensity.services.manual_drivers import load_manual_drivers
from thermodensity.services.manual_files import Binding, Document
from thermodensity.services.model_service import ModelService


def display_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)


DensityRequest = GridRequest | PointTimeSeriesRequest | SectionTimeSeriesRequest
ManualInput = Path | dict[str, Document] | None


def density_csv(
    models: ModelService,
    request: DensityRequest,
    document: Document,
    cancelled: Event | None = None,
) -> tuple[dict[str, ManualValue], dict[str, Any]]:
    if document.binding.interpolation:
        raise ValueError("密度模拟手动驱动必须逐时刻精确匹配，不接受轨道取样选项")
    meta = models.registry.get(request.model).get_metadata()
    times = (utc(request.time),) if isinstance(request, GridRequest) else request.times_utc
    table, source = document.load(layout(meta, request.model_options), times, cancelled)
    rows = {t: i for i, t in enumerate(table.times)}
    missing = [t for t in times if t not in rows]
    if missing:
        raise ValueError(f"缺少 {len(missing)} 个请求时刻，首个缺失 UTC 为 {stamp(missing[0])}")
    if source.scenario == "forecast" and not request.quality_policy.allow_predicted:
        raise ValueError("外部预报需要启用「接受预报驱动」")
    indices = [rows[t] for t in times]
    sampling = (
        request.point_request() if isinstance(request, GridRequest) else request.sampling_request()
    )
    items = {}
    for name, req in table.fields.items():
        check_cancelled(cancelled)
        values = np.column_stack([table.columns[label] for label in headings(req)])[indices]
        if req.width == 1:
            values = values[:, 0]
        if isinstance(request, GridRequest):
            values = values[0]
        elif isinstance(request, SectionTimeSeriesRequest):
            values = values[:, None, ...]
        items[name] = ManualValue(values, req.unit, req.expected_tags(sampling), source)
    models.prepare(sampling, items)
    return items, {
        **table.preview(times),
        "matched": len(times),
        "unused": len(table.times) - len(times),
    }


def reload_csv(
    models: ModelService, request: GridRequest, root: Path, source: dict[str, Any]
) -> dict[str, ManualValue]:
    binding = Binding.model_validate(
        {
            "model": request.model,
            "upload": "archive",
            "sha256": source["sha256"],
            "scenario": source["scenario"],
            "source": source["source"],
            **(
                {k: source[k] for k in ("issued_at", "valid_start", "valid_end")}
                if source["scenario"] == "forecast"
                else {}
            ),
        }
    )
    path = root / "raw" / "manual" / f"{binding.sha256}.csv"
    if path.resolve() != path or file_sha256(path) != binding.sha256:
        raise ValueError("手动 CSV 原件校验失败")
    document = Document(binding, source["filename"], path.read_bytes(), root)
    return density_csv(models, request, document)[0]


def prepare_manual(
    models: ModelService,
    requests: Sequence[GridRequest | PointTimeSeriesRequest | SectionTimeSeriesRequest],
    path: ManualInput,
    cancelled: Event | None = None,
) -> tuple[dict[str, dict[str, ManualValue]], str]:
    """Return frozen drivers for Manual requests and a human-readable preview."""
    selected = [request for request in requests if request.driver_mode == DriverMode.MANUAL]
    if not selected:
        return {}, ""
    if path is None:
        raise ValueError("Manual 模式需要导入驱动 JSON")
    if isinstance(path, dict):
        group = {}
        for request in selected:
            doc = path[request.model]
            try:
                group[request.model], _ = density_csv(models, request, doc, cancelled)
            except (DriverError, ValueError, TypeError) as error:
                raise ValueError(f"{request.model} · {doc.filename} · {error}") from error
        for doc in path.values():
            check_cancelled(cancelled)
            doc.archive()
        return group, ""
    contents = load_manual_drivers(path)
    drivers = {request.model: contents.get(request.model, {}) for request in selected}
    preview = {}
    errors = []
    for request in selected:
        items = drivers[request.model]
        preview[request.model] = {
            name: {
                "值": value.values,
                "单位": value.unit,
                "UTC 标签": value.time_tags,
                "文件 SHA-256": value.source.file_hash,
            }
            for name, value in items.items()
        }
        try:
            sampling = (
                request.sampling_request()
                if isinstance(request, (PointTimeSeriesRequest, SectionTimeSeriesRequest))
                else request.point_request()
            )
            prepared = models.prepare(sampling, items)
            if isinstance(request, SectionTimeSeriesRequest):
                for trace in driver_traces(request.model, sampling, prepared.drivers):
                    if trace.spatial:
                        note = (
                            f"同一 UTC 的 {trace.spatial.positions} 个位置存在不同值。"
                            "计算保留各位置原值，扰动曲线按分量显示空间中位数和范围。"
                        )
                        entry = preview[request.model][trace.parameter]
                        preview[request.model][trace.parameter] = {"空间差异": note, **entry}
        except (ThermoDensityError, ValueError, TypeError) as error:
            errors.append(f"{request.model}: {error}")
    if errors:
        raise ValueError("\n".join(errors) + "\n\n" + display_json(preview))
    return drivers, display_json(preview)
