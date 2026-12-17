"""One schema and parser for prepared model inputs in both simulators."""

import csv
import io
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from hashlib import sha256
from math import isfinite
from threading import Event
from typing import Any

import numpy as np

from thermodensity.core.exceptions import DriverError, SimulationCancelled
from thermodensity.models.base import DriverRequirement, ModelMetadata
from thermodensity.models.tmd_resnet.features import HISTORY_NAMES
from thermodensity.models.tmd_resnet.screening import MANUAL_FILL_VALUES, check_manual_fill
from thermodensity.orbit.schemas import Parameter
from thermodensity.orbit.time_system import utc

MAX_BYTES = 16 * 1024 * 1024
MAX_ROWS = 300001
MAX_CELLS = 1_200_000


def check_cancelled(cancelled: Event | None) -> None:
    if cancelled and cancelled.is_set():
        raise SimulationCancelled("已取消手动文件处理")


def stamp(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def layout(meta: ModelMetadata, options: Mapping[str, str]) -> ModelMetadata:
    """Absent NRL mode accepts either complete header. Explicit modes are binding."""
    mode = options.get("geomagnetic_activity")
    if meta.model_id == "nrlmsis21":
        if mode == "storm_interp":
            raise ValueError("手动驱动不支持 storm_interp，请选择日 Ap 或风暴并填入已准备的值")
        if mode == "daily":
            return replace(meta, optional_drivers=())
        if mode == "storm":
            return replace(
                meta,
                required_drivers=(*meta.required_drivers, *meta.optional_drivers),
                optional_drivers=(),
            )
    return meta


def headings(req: DriverRequirement) -> list[str]:
    return [f"{req.name}{f'[{i}]' if req.width > 1 else ''} ({req.unit})" for i in range(req.width)]


def environment_columns(metadata: ModelMetadata) -> dict[str, tuple[str, int, str]]:
    return {
        column: (r.name, i, r.unit)
        for r in (*metadata.required_drivers, *metadata.optional_drivers)
        for i, column in enumerate(headings(r))
    }


def template(metadata: ModelMetadata, times: Iterable[str], cancelled: Event | None = None) -> str:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    columns = environment_columns(metadata)
    writer.writerow(["time_utc", *columns])
    row = ["REPLACE_WITH_VALUE"] * len(columns)
    for time in times:
        check_cancelled(cancelled)
        writer.writerow([time, *row])
    return stream.getvalue()


@dataclass(frozen=True)
class Table:
    times: list[datetime]
    fields: dict[str, DriverRequirement]
    columns: dict[str, list[float]]
    digest: str

    def check_sampling(self, interpolation: str) -> None:
        if len(self.times) < 2:
            raise ValueError("轨道 CSV 至少需要两个 UTC 节点")
        if "dTc" in self.fields and interpolation != "step":
            raise ValueError("Manual dTc requires integer K and step sampling（仅限阶梯取样）")

    def orbit_drivers(
        self, interpolation: str, source: str, cancelled: Event | None = None
    ) -> list[tuple[str, list[dict[str, Any]]]]:
        self.check_sampling(interpolation)
        drivers = []
        for name, req in self.fields.items():
            method = interpolation
            if method == "tmd_minute_linear":
                method = "linear" if name in HISTORY_NAMES else "step"
            parts = []
            for column in headings(req):
                check_cancelled(cancelled)
                parts.append(
                    Parameter.model_validate(
                        {
                            "mode": "series",
                            "unit": req.unit,
                            "source": source,
                            "file_sha256": self.digest,
                            "interpolation": method,
                            "samples": list(zip(self.times, self.columns[column], strict=True)),
                        }
                    ).model_dump(mode="json")
                )
            drivers.append((name, parts))
        return drivers

    def preview(self, used: tuple[datetime, ...]) -> dict[str, Any]:
        sample = sorted(
            {0, len(self.times) - 1, min(1, len(self.times) - 1), max(0, len(self.times) - 2)}
        )
        return {
            "sha256": self.digest,
            "rows": len(self.times),
            "coverage": [stamp(self.times[0]), stamp(self.times[-1])],
            "used": [stamp(t) for t in dict.fromkeys((*used[:2], *used[-2:]))],
            "columns": ["time_utc", *self.columns],
            "sample": [
                [stamp(self.times[i]), *(v[i] for v in self.columns.values())] for i in sample
            ],
            "tags": {
                stamp(t): {
                    name: list(map(stamp, r.time_tags(t))) for name, r in self.fields.items()
                }
                for t in dict.fromkeys((used[0], used[-1]))
            },
        }


def parse_csv(content: bytes, metadata: ModelMetadata, cancelled: Event | None = None) -> Table:
    check_cancelled(cancelled)
    if len(content) > MAX_BYTES:
        raise ValueError("CSV 最大 16 MiB")
    try:
        reader = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        labels = next(reader, [])
        if not labels or labels[0] != "time_utc" or len(set(labels)) != len(labels):
            raise ValueError("请使用所选模型的 CSV 模板，首列应为 time_utc，表头不能重复")
        labels = labels[1:]
        unknown = set(labels) - environment_columns(metadata).keys()
        if unknown:
            raise ValueError(f"模板字段或单位不匹配（template and units）{min(unknown)[:120]}")
        fields = {}
        by_column = {}
        for req in (*metadata.required_drivers, *metadata.optional_drivers):
            expected = headings(req)
            missing = set(expected) - set(labels)
            if len(missing) == len(expected):
                if req in metadata.required_drivers:
                    raise ValueError(
                        f"缺少必填项（missing required drivers）{req.name} ({req.unit})"
                    )
                continue
            if missing:
                raise ValueError(
                    f"请补齐所有分量（provide every vector component）{sorted(missing)}"
                )
            fields[req.name] = req
            by_column.update(dict.fromkeys(expected, req))
        if not fields:
            raise ValueError("CSV 没有驱动字段")
        columns: dict[str, list[float]] = {label: [] for label in labels}
        times: list[datetime] = []
        for row in reader:
            line = reader.line_num
            check_cancelled(cancelled)
            if len(times) >= MAX_ROWS or (len(times) + 1) * len(labels) > MAX_CELLS:
                raise ValueError(f"第 {line} 行超过限制（{MAX_ROWS} 行、{MAX_CELLS} 个驱动值）")
            if len(row) != len(labels) + 1:
                raise ValueError(f"第 {line} 行需要 {len(labels) + 1} 列，实际 {len(row)} 列")
            try:
                time = utc(row[0])
            except ValueError as error:
                raise ValueError(f"第 {line} 行 time_utc 需要带时区的 UTC 时间，{error}") from error
            if times and time <= times[-1]:
                raise ValueError(f"第 {line} 行 UTC 必须严格递增且不重复（strictly increasing）")
            times.append(time)
            for label, cell in zip(labels, row[1:], strict=True):
                req = by_column[label]
                try:
                    if "_" in cell:
                        raise ValueError("invalid separator")
                    value = float(cell)
                except ValueError as error:
                    raise ValueError(
                        f"第 {line} 行 {label} 需要数值（require a number）"
                    ) from error
                if not isfinite(value) or not req.minimum <= value <= req.maximum:
                    raise ValueError(
                        f"第 {line} 行 {label} 需要 {req.minimum:g} 至 {req.maximum:g} 的有限值"
                    )
                if req.name == "dTc" and not value.is_integer():
                    raise ValueError(f"第 {line} 行 {label} 需要整数 K（dTc requires integer K）")
                if metadata.model_id == "tmd_resnet" and req.name == "sw_v" and value <= 0:
                    raise ValueError(f"第 {line} 行 {label} 应大于 0")
                columns[label].append(value)
    except UnicodeDecodeError as error:
        raise ValueError("CSV 需要 UTF-8 编码") from error
    except csv.Error as error:
        raise ValueError(f"CSV 格式错误，第 {reader.line_num} 行，{error}") from error
    if not times:
        raise ValueError("CSV 缺少数据行")
    if metadata.model_id == "tmd_resnet":
        for label, values in columns.items():
            name = by_column[label].name
            try:
                check_manual_fill(name, values)
            except DriverError as error:
                marker = MANUAL_FILL_VALUES[name]
                line = next(
                    i for i, v in enumerate(values, 2) if v in (marker, float(np.float32(marker)))
                )
                raise DriverError(
                    f"第 {line} 行 {label} 与 OMNI 缺测码 {marker} 相同，CSV 不能使用缺测码"
                ) from error
    return Table(times, fields, columns, sha256(content).hexdigest())
