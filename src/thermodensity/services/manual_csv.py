"""One schema and parser for prepared model inputs in both simulators."""

import csv
import io
from bisect import bisect_left
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from functools import cached_property
from hashlib import sha256
from math import isfinite
from threading import Event
from typing import Any

import numpy as np

from thermodensity.core.exceptions import DriverError, SimulationCancelled
from thermodensity.core.interpolation import linear_value
from thermodensity.models.base import DriverRequirement, ModelMetadata
from thermodensity.models.tmd_resnet.features import HISTORY_NAMES, WINDOW_HOURS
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
    columns: dict[str, list[float | None]]
    digest: str

    @cached_property
    def nodes(self) -> dict[str, list[int]]:
        return {
            name: [i for i, v in enumerate(column) if v is not None]
            for name, column in self.columns.items()
        }

    @property
    def coverage(self) -> tuple[datetime, datetime]:
        return (
            max(self.times[indices[0]] for indices in self.nodes.values()),
            min(self.times[indices[-1]] for indices in self.nodes.values()),
        )

    def require_coverage(self, times: tuple[datetime, ...]) -> None:
        missing = [
            f"{name} ({stamp(self.times[indices[0]])} 至 {stamp(self.times[indices[-1]])})"
            for name, indices in self.nodes.items()
            if not self.times[indices[0]] <= times[0] <= times[-1] <= self.times[indices[-1]]
        ]
        if missing:
            raise ValueError("以下字段未覆盖请求 UTC 时段，禁止外推：" + "、".join(missing))

    def sample(
        self, times: tuple[datetime, ...], cancelled: Event | None = None, *, exact: bool = False
    ) -> tuple[dict[str, list[float]], dict[str, Any]]:
        self.require_coverage(times)
        used: set[int] = set()
        result: dict[str, list[float]] = {}
        counts = {}
        for label, indices in self.nodes.items():
            check_cancelled(cancelled)
            column = self.columns[label]
            axis = [self.times[i] for i in indices]
            values = []
            count = 0
            for t in times:
                right = bisect_left(axis, t)
                j = indices[right]
                used.add(j)
                v = column[j]
                assert v is not None
                if axis[right] != t:
                    if exact:
                        raise ValueError(f"历史文件缺少精确节点 {label} {stamp(t)}")
                    i = indices[right - 1]
                    used.add(i)
                    left = column[i]
                    assert left is not None
                    v = linear_value(
                        left,
                        v,
                        t - self.times[i],
                        self.times[j] - self.times[i],
                        integer=label == "dTc (K)",
                    )
                    count += 1
                values.append(v)
            result[label] = values
            counts[label] = count
        return result, {
            **self.preview(times),
            "matched": len(times),
            "unused": len(self.times) - len(used),
            "sampling": "exact" if exact else "linear",
            "interpolated": sum(counts.values()),
            "linear_counts": counts,
        }

    def check_sampling(self) -> None:
        for name, indices in self.nodes.items():
            if len(indices) < 2:
                raise ValueError(f"轨道 CSV 每列至少需要两个 UTC 节点，缺少 {name}")

    def orbit_drivers(
        self, interpolation: str, source: str, cancelled: Event | None = None
    ) -> list[tuple[str, list[dict[str, Any]]]]:
        self.check_sampling()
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
                            "samples": [
                                (self.times[i], self.columns[column][i]) for i in self.nodes[column]
                            ],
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
            "coverage": list(map(stamp, self.coverage)),
            "nodes": {name: len(indices) for name, indices in self.nodes.items()},
            "geomagnetic_activity": ("storm" if "ap_history" in self.fields else "daily")
            if "Ap" in self.fields
            else None,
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
        columns: dict[str, list[float | None]] = {label: [] for label in labels}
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
            if not any(cell.strip() for cell in row[1:]):
                raise ValueError(f"第 {line} 行没有任何驱动值")
            times.append(time)
            for label, cell in zip(labels, row[1:], strict=True):
                if not cell.strip():
                    columns[label].append(None)
                    continue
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
    for label, values in columns.items():
        if all(value is None for value in values):
            raise ValueError(f"{label} 为空列，至少需要一个有效节点")
    if metadata.model_id == "tmd_resnet":
        for label, values in columns.items():
            name = by_column[label].name
            try:
                check_manual_fill(name, [v for v in values if v is not None])
            except DriverError as error:
                marker = MANUAL_FILL_VALUES[name]
                line = next(
                    i for i, v in enumerate(values, 2) if v in (marker, float(np.float32(marker)))
                )
                raise DriverError(
                    f"第 {line} 行 {label} 与 OMNI 缺测码 {marker} 相同，CSV 不能使用缺测码"
                ) from error
    return Table(times, fields, columns, sha256(content).hexdigest())


def _meaning(model: str, field: DriverRequirement, index: int) -> str:
    name = field.name
    if model == "nrlmsis21":
        if name == "ap_history":
            if index < 4:
                return ("当前" if not index else f"此前 {3 * index} 小时") + "所在的 3 小时 ap"
            return (
                "此前 "
                + ("12–33" if index == 4 else "36–57")
                + " 小时的八个 3 小时 ap 的算术平均值"
            )
        return {
            "F10.7": "前一日观测的 10.7 cm 太阳射电通量",
            "F10.7_81d": "以当日为中心，前后各 40 日及当日共 81 日的观测 F10.7 算术平均值",
            "Ap": "当日地磁 Ap 指数",
        }[name]
    if model == "jb2008":
        if name == "dTc":
            return (
                "当前 UTC 的 SET 地磁暴温度修正量，填整数 K，插值后取最近整数，恰好半整数向上取整"
            )
        meaning, lag = {
            "F": ("10.7 cm 太阳射电通量", 1),
            "S": ("太阳极紫外指数", 1),
            "M": ("太阳中紫外指数", 2),
            "Y": ("太阳 X 射线与莱曼 α 复合指数", 5),
        }[name[0]]
        average = "，取以该滞后日为中心的 SET 81 日平均值" if name.endswith("_81d") else ""
        return f"前 {lag} 日的{meaning}{average}"
    if model == "tmd_resnet" and name in HISTORY_NAMES:
        meaning = {
            "symh": "对称环电流指数 SYM-H",
            "ae": "极光电集流指数 AE",
            "bx": "行星际磁场 GSM X 分量",
            "by": "行星际磁场 GSM Y 分量",
            "bz": "行星际磁场 GSM Z 分量",
            "sw_n": "太阳风质子数密度",
            "sw_v": "太阳风速度",
            "sw_t": "太阳风质子温度",
        }[name]
        endpoint = "t" if name in {"symh", "ae"} else "t−8 分钟"
        window = "端点所在分钟的当前值"
        if index:
            a, b = WINDOW_HOURS[index - 1]
            window = f"此前 {a}–{b} 小时内有效分钟值的算术平均值，区间 [端点−{b}h, 端点−{a}h)"
        return f"{meaning}，以 {endpoint} 为端点，{window}"
    return field.description


def readme(meta: ModelMetadata) -> str:
    """Generate the column guide from exactly the schema used for this file."""
    lines = [
        f"{meta.model_name} 手动驱动 CSV 填写说明",
        "使用 UTF-8 和英文逗号，保留表头和单位。替换所有 REPLACE_WITH_VALUE，可增删数据行。",
        "每行至少填一个驱动值。可不等间隔、各列错时填写，空格或空单元格表示该列在此时没有节点。",
        "每列及每个数组分量独立取样。精确命中时使用原值，其余在相邻有效节点间按原始单位线性插值。",
        "每列必须覆盖整个模拟时段，不外推、不补零、不沿用末值。单节点只适用于该时刻的单点时间计算。",
        "拒绝空列、非有限值、缺测码和越界值。请先完成各行所需的滞后及历史平均，程序不会重复计算。",
        "数值范围含端点，另有注明的除外。上传时仅选择解压后的 CSV。"
        "预报文件还须在界面声明来源、签发和有效期。",
        "",
        "1. time_utc  模拟节点时刻 t，UTC，ISO 8601 带时区，严格递增且不能重复。",
    ]
    headers = ["time_utc"]
    example = []
    for field in (*meta.required_drivers, *meta.optional_drivers):
        for index, label in enumerate(headings(field)):
            headers.append(label)
            limits = f"{field.minimum:g} 至 {field.maximum:g}"
            if field.name == "sw_v":
                limits += "（不含 0）"
            if meta.model_id == "tmd_resnet" and field.name in MANUAL_FILL_VALUES:
                limits += f"，不得填缺测码 {MANUAL_FILL_VALUES[field.name]:g}"
            lines.append(
                f"{len(headers)}. {label}  {_meaning(meta.model_id, field, index)}，"
                f"范围 {limits} {field.unit}。"
            )
            value = {
                "Ap": 8,
                "ap_history": 8,
                "symh": -12,
                "bx": 3,
                "by": 2,
                "bz": -3,
                "sw_n": 5,
                "sw_v": 420,
                "sw_t": 95000,
                "dTc": 4,
            }.get(field.name, 120)
            example.append(str(min(field.maximum, max(field.minimum, value))))
    lines.extend(
        [
            "",
            "合成示例（仅演示格式）",
            ",".join(headers),
            ",".join(["2025-01-01T00:00:00Z", *example]),
            ",".join(["2025-01-01T01:00:00Z", *([""] * (len(example) - 1)), example[-1]]),
            ",".join(["2025-01-01T02:00:00Z", *example]),
        ]
    )
    return "\n".join(lines) + "\n"
