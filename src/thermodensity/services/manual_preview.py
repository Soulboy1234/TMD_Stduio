"""Validate a Manual JSON document against the selected requests before a run."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from thermodensity.core.exceptions import ThermoDensityError
from thermodensity.core.grid import GridRequest
from thermodensity.core.schemas import DriverMode
from thermodensity.core.section import SectionTimeSeriesRequest
from thermodensity.core.time_series import PointTimeSeriesRequest
from thermodensity.models.base import driver_traces
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.services.manual_drivers import load_manual_drivers
from thermodensity.services.model_service import ModelService


def display_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)


def prepare_manual(
    models: ModelService,
    requests: Sequence[GridRequest | PointTimeSeriesRequest | SectionTimeSeriesRequest],
    path: Path | None,
) -> tuple[dict[str, dict[str, ManualValue]], str]:
    """Return frozen drivers for Manual requests and a human-readable preview."""
    selected = [request for request in requests if request.driver_mode == DriverMode.MANUAL]
    if not selected:
        return {}, ""
    if path is None:
        raise ValueError("Manual 模式需要导入驱动 JSON")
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
