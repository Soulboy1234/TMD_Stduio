"""Bounded, JSON-ready provenance for the console panels.

The DuckDB run history keeps every request array and every driver sample; the
browser only has to explain where the numbers came from. Shipping those arrays
to the page made a single 193-sample, 2° section 41 MB of JSON, and the console
then stringified it into a 68 MB text node, so every layout pass blocked the
tab and a click looked like a freeze. The summaries here keep the traceable
facts — run id, model, provider, sources, quality flags, sample counts, value
ranges — and leave the per-point arrays where they already live: the run
history and the exported scientific files.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping
from typing import Any

#: 逐点数组只保留统计摘要；完整数值仍在 DuckDB 运行历史与导出文件里。
PROVENANCE_NOTE = (
    "驱动与坐标按摘要显示：样本数、时间范围与数值范围来自逐点记录，"
    "完整数组保存在运行历史与导出文件中，需要逐点核对时请打开运行历史详情或导出结果。"
)
#: 标量字段原样保留；request 与 inputs 另行摘要。
SCALAR_KEYS = (
    "run_id",
    "model_id",
    "model_name",
    "model_version",
    "package_version",
    "git_commit",
    "status",
    "driver_mode",
    "driver_interpolation",
    "provider_id",
    "provenance_status",
    "time_utc",
    "altitude_km",
    "grid_resolution_deg",
    "runtime_seconds",
    "started_at_utc",
    "input_hash",
    "result_hash",
    "output_path",
    "output_availability",
    "output_sha256",
    "cache_key",
    "cached_from_run_id",
    "task_id",
    "error_message",
)
#: request 中保留原样的标量设置。
REQUEST_SCALARS = (
    "model",
    "driver_mode",
    "driver_interpolation",
    "quality_policy",
    "synchronize",
    "chunk_size",
    "model_options",
    "grid",
    "manual_source",
    "rerun_of",
    "driver_revision_changed",
)
#: inputs 中保留原样的标量设置。
INPUT_SCALARS = (
    "parameter",
    "unit",
    "method",
    "source",
    "product_id",
    "version_code",
    "quality_flag",
    "processing_level",
    "time_utc",
    "value",
)
#: 单个输入最多保留的来源记录条数；超出时明确记为省略而不是静默截断。
MAX_SOURCE_RECORDS = 8


def _plain(value: Any) -> Any:
    """Make one stored scalar JSON-ready: UUIDs and timestamps become strings."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(item) for item in value]
    return str(value)


def _is_array(item: Any) -> bool:
    return not isinstance(item, (str, bytes, Mapping)) and isinstance(item, Iterable)


def _collect_numbers(values: Iterable[Any], numbers: list[float]) -> int:
    """Count all leaves in one pass, retaining only finite values for the median."""
    count = 0
    for item in values:
        if isinstance(item, float) or (isinstance(item, int) and not isinstance(item, bool)):
            number = float(item)
            if math.isfinite(number):
                numbers.append(number)
        elif _is_array(item):
            count += _collect_numbers(item, numbers)
            continue
        count += 1
    return count


def _median(numbers: list[float]) -> float:
    numbers.sort()
    middle = len(numbers) // 2
    if len(numbers) % 2:
        return numbers[middle]
    return (numbers[middle - 1] + numbers[middle]) / 2


def numeric_summary(values: Any) -> dict[str, Any] | None:
    """Sample count plus the finite value range of one stored array.

    ``count`` 是数组元素总数（含空值），``valid`` 才是参与统计的有限数值个数，
    这样缺测不会被摘要掩盖。
    """
    numbers: list[float] = []
    count = _collect_numbers((values,), numbers)
    if not numbers:
        return None
    return {
        "count": count,
        "valid": len(numbers),
        "min": min(numbers),
        "max": max(numbers),
        "median": _median(numbers),
    }


def array_shape(values: Any) -> list[int]:
    """Nested lengths of a stored array: ``[samples]``, ``[time, point]``, ``[lat, lon]``.

    The shape keeps the structure legible without guessing which axis is a
    vector component and which is a spatial grid.
    """
    shape: list[int] = []
    current: Any = values
    while isinstance(current, (list, tuple)) and current:
        shape.append(len(current))
        current = current[0]
        if len(shape) >= 3:
            break
    return shape


def stamp_summary(values: Any) -> dict[str, Any] | None:
    """Count and first/last label of one stored time-tag array."""
    count = 0
    first = last = None

    def visit(items: Iterable[Any]) -> None:
        nonlocal count, first, last
        for item in items:
            if type(item) is not str:
                if item is None:
                    continue
                if _is_array(item):
                    visit(item)
                    continue
                item = str(item)
            if first is None:
                first = item
            last = item
            count += 1

    visit((values,))
    if not count:
        return None
    return {"count": count, "first": first, "last": last}


def request_summary(request: Mapping[str, Any] | None) -> dict[str, Any]:
    """Coordinate arrays become counts and ranges; the settings stay literal."""
    if not isinstance(request, Mapping):
        return {}
    summary = {key: _plain(request[key]) for key in REQUEST_SCALARS if key in request}
    times = stamp_summary(request.get("time_utc"))
    if times is not None:
        summary["time_utc"] = times
    for name in ("altitude_km", "latitude_deg", "longitude_deg"):
        values = numeric_summary(request.get(name))
        if values is not None:
            summary[name] = values
    return summary


def source_summary(sources: Any) -> list[dict[str, Any]]:
    """Keep each source's identity and quality, dropping its own tag arrays."""
    if not isinstance(sources, (list, tuple)):
        return []
    kept: list[dict[str, Any]] = []
    for item in list(sources)[:MAX_SOURCE_RECORDS]:
        if not isinstance(item, Mapping):
            continue
        entry = {
            key: _plain(item.get(key))
            for key in (
                "data_source",
                "product_id",
                "source_version",
                "method",
                "interpolation_status",
                "prediction_status",
                "quality_flags",
                "file_hash",
                "source_file",
                "observation_revision_ids",
                "affected_time_windows",
            )
            if key in item
        }
        tags = stamp_summary(item.get("source_time_tags"))
        if tags is not None:
            entry["source_time_tags"] = tags
        kept.append(entry)
    if len(sources) > MAX_SOURCE_RECORDS:
        kept.append({"omitted": len(sources) - MAX_SOURCE_RECORDS})
    return kept


def input_summary(item: Mapping[str, Any]) -> dict[str, Any]:
    """One driver: identity, sources and ranges instead of every sample."""
    summary = {key: _plain(item[key]) for key in INPUT_SCALARS if key in item}
    # A long TMD series can otherwise ship the same UTC bracket array in
    # every driver. Preserve full records in history and scientific exports.
    method = summary.get("method")
    if isinstance(method, str) and '"time_sampling"' in method:
        try:
            details = json.loads(method)
            brackets = details["time_sampling"]["brackets"]
            if isinstance(brackets, list) and len(brackets) > 2:
                details["time_sampling"]["brackets"] = {
                    "count": len(brackets),
                    "first": brackets[0],
                    "last": brackets[-1],
                }
                summary["method"] = json.dumps(details, ensure_ascii=False)
        except (KeyError, ValueError, TypeError):
            pass  # Other providers and legacy methods may use free text.
    values = item.get("actual_driver_values")
    tags = stamp_summary(item.get("driver_time_tags"))
    if tags is not None:
        summary["driver_time_tags"] = tags
    # ``shape`` 始终写出：标量驱动为 ``[]``，缺数组与一维数组不会混淆。
    summary["shape"] = array_shape(values)
    values_summary = numeric_summary(values)
    if values_summary is not None:
        summary["actual_driver_values"] = values_summary
    summary["sources"] = source_summary(item.get("source_records"))
    return summary


def provenance_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Compact copy of one persisted run record for browser display."""
    summary = {key: _plain(record[key]) for key in SCALAR_KEYS if key in record}
    summary["request"] = request_summary(record.get("request"))
    inputs = record.get("inputs")
    summary["inputs"] = (
        [input_summary(item) for item in inputs if isinstance(item, Mapping)]
        if isinstance(inputs, (list, tuple))
        else []
    )
    metadata = record.get("calculation_metadata")
    if isinstance(metadata, Mapping):
        summary["calculation_metadata"] = dict(metadata)
    artifacts = record.get("artifacts")
    if isinstance(artifacts, (list, tuple)):
        summary["artifacts"] = [
            {key: item.get(key) for key in ("path", "format", "sha256") if key in item}
            for item in artifacts
            if isinstance(item, Mapping)
        ]
    summary["per_point_arrays"] = "summarized"
    summary["note"] = PROVENANCE_NOTE
    return summary


def provenance_records(records: Any) -> list[dict[str, Any]]:
    """Compact every record of a result group; unknown entries are skipped."""
    if not isinstance(records, (list, tuple)):
        return []
    return [provenance_record(item) for item in records if isinstance(item, Mapping)]
