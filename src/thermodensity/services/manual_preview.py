"""Validate, freeze and reload density drivers from per-model CSV files."""

from collections.abc import Sequence
from pathlib import Path
from threading import Event
from typing import Any

import numpy as np

from thermodensity.core.exceptions import DriverError
from thermodensity.core.files import file_sha256
from thermodensity.core.grid import GridRequest
from thermodensity.core.schemas import DriverMode
from thermodensity.core.section import SectionTimeSeriesRequest
from thermodensity.core.time_series import PointTimeSeriesRequest
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.orbit.time_system import utc
from thermodensity.services.manual_csv import check_cancelled, headings, layout, stamp
from thermodensity.services.manual_files import Binding, Document
from thermodensity.services.model_service import ModelService

DensityRequest = GridRequest | PointTimeSeriesRequest | SectionTimeSeriesRequest
ManualInput = dict[str, Document]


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
    requests: Sequence[DensityRequest],
    documents: ManualInput,
    cancelled: Event,
) -> dict[str, dict[str, ManualValue]]:
    """Archive the originals only after all selected CSVs pass validation."""
    group = {}
    for request in requests:
        if request.driver_mode != DriverMode.MANUAL:
            continue
        doc = documents[request.model]
        try:
            group[request.model], _ = density_csv(models, request, doc, cancelled)
        except (DriverError, ValueError, TypeError) as error:
            raise ValueError(f"{request.model} · {doc.filename} · {error}") from error
    for doc in documents.values():
        check_cancelled(cancelled)
        doc.archive()
    return group
