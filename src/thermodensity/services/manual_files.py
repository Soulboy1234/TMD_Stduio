"""Workspace-local uploads and per-use declarations. Never open user-supplied paths."""

import base64
import csv
import io
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from threading import Event
from typing import Any, Literal
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from pydantic import BaseModel, ConfigDict, Field

from thermodensity.core.files import atomic_output, file_sha256
from thermodensity.core.schemas import DriverMode, ManualCSVSource
from thermodensity.models.base import ModelMetadata
from thermodensity.orbit.schemas import SYNTHETIC_CSV_DIGESTS, SYNTHETIC_DRIVER_SOURCE
from thermodensity.orbit.time_system import utc
from thermodensity.services.manual_csv import (
    MAX_BYTES,
    Table,
    check_cancelled,
    parse_csv,
    stamp,
    template,
)


def _date(value: str, field: str) -> datetime:
    try:
        return utc(value)
    except ValueError as error:
        raise ValueError(f"{field} UTC 需要带时区的 ISO 8601 时间") from error


class Binding(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, str_strip_whitespace=True)
    model: str
    upload: str
    sha256: str = Field(pattern="^[a-f0-9]{64}$")
    scenario: Literal["hypothetical", "historical", "forecast"] | None = None
    source: str | None = Field(default=None, max_length=500, pattern=r"^[^\r\n]*$")
    issued_at: str | None = None
    valid_start: str | None = None
    valid_end: str | None = None
    use_coverage: bool = False
    interpolation: Literal["step", "linear", "tmd_minute_linear"] | None = None


@dataclass(frozen=True)
class Document:
    binding: Binding
    filename: str
    content: bytes
    root: Path

    @property
    def relative(self) -> str:
        return f"raw/manual/{self.binding.sha256}.csv"

    def archive(self) -> None:
        path = self.root / self.relative
        if path.resolve() != self.root.resolve() / self.relative:
            raise ValueError("手动驱动归档目录不能包含符号链接")
        if path.exists():
            if file_sha256(path) != self.binding.sha256:
                raise ValueError("已归档的 CSV 文件校验失败，请检查数据根")
            return
        with atomic_output(path, replace=False) as temporary:
            temporary.write_bytes(self.content)

    def load(
        self,
        meta: ModelMetadata,
        times: tuple[datetime, ...],
        cancelled: Event | None,
    ) -> tuple[Table, ManualCSVSource]:
        b = self.binding
        table = parse_csv(self.content, meta, cancelled)
        if table.digest != b.sha256:
            raise ValueError("CSV 文件校验失败，请重新选择原件")
        forecast = b.scenario == "forecast"
        if b.scenario in {"historical", "forecast"} and (
            b.source == SYNTHETIC_DRIVER_SOURCE or table.digest in SYNTHETIC_CSV_DIGESTS
        ):
            raise ValueError("合成默认驱动不能标记为历史或预报")
        issued = None
        start, end = table.times[0], table.times[-1]
        if forecast:
            if not b.source or not b.issued_at:
                raise ValueError("外部预报需要填写来源和签发 UTC")
            issued = _date(b.issued_at, "签发")
            if not b.use_coverage:
                if not b.valid_start or not b.valid_end:
                    raise ValueError("请确认预报有效期与文件覆盖一致，或填写提供方有效期")
                start, end = _date(b.valid_start, "有效期起始"), _date(b.valid_end, "有效期结束")
            elif b.valid_start or b.valid_end:
                raise ValueError("请只选择一种预报有效期")
            if issued > start:
                raise ValueError("签发 UTC 不能晚于预报有效期起点")
            if not start <= times[0] <= times[-1] <= end:
                raise ValueError("预报有效期未覆盖任务 UTC 时段")
        elif b.issued_at or b.valid_start or b.valid_end or b.use_coverage:
            raise ValueError("仅外部预报可填写签发时间和有效期")
        source = ManualCSVSource(
            "user",
            "manual-csv",
            source_file=self.relative,
            file_hash=table.digest,
            source_version=b.source or None,
            filename=self.filename,
            scenario=b.scenario,
            issued_at=stamp(issued) if issued else None,
            valid_start=stamp(start),
            valid_end=stamp(end),
            quality_flags=("unknown", "predicted") if forecast else ("unknown",),
            prediction_status="predicted" if forecast else "unknown",
            interpolation_status="none",
        )
        return table, source

    def orbit(
        self,
        meta: ModelMetadata,
        times: tuple[datetime, datetime],
        cancelled: Event,
        *,
        preview: bool = False,
    ) -> dict[str, Any]:
        if not meta.orbit_supported or DriverMode.MANUAL not in meta.supported_driver_modes:
            raise ValueError("该模型不支持手动轨道输入")
        table, source = self.load(meta, times, cancelled)
        if not table.times[0] <= times[0] < times[-1] <= table.times[-1]:
            raise ValueError("轨道至少需要两个节点，文件覆盖须包含整个传播时段")
        method = self.binding.interpolation or (
            "linear" if meta.model_id == "tmd_resnet" else "step"
        )
        if method == "tmd_minute_linear" and meta.model_id != "tmd_resnet":
            raise ValueError("仅 TMD 支持分钟线性取样")
        label = source.source_version or "来源未说明"
        if not source.scenario:
            label += " · 默认情景模拟"
        if preview:
            table.check_sampling(method)
            return {**table.preview(times), "sampling": method}
        drivers = table.orbit_drivers(method, f"{self.filename} · {label} · CSV v1", cancelled)
        return {
            "manual_csv": {
                "format": "csv-v1",
                "filename": self.filename,
                "sha256": table.digest,
                "declared": source.scenario is not None,
            },
            "source": label,
            "scenario": source.scenario or "hypothetical",
            "issued_at": source.issued_at,
            "valid_start": source.valid_start,
            "valid_end": source.valid_end,
            "drivers": drivers,
        }


@dataclass
class Upload:
    filename: str
    total: int
    data: bytearray = field(default_factory=bytearray)
    touched: float = field(default_factory=time.monotonic)


class ManualFiles:
    """Access is serialized by StudioServer's submission lock. Jobs receive immutable bytes."""

    def __init__(self, root: Path):
        self.root = root
        self.uploads: dict[str, Upload] = {}

    def _expire(self) -> None:
        now = time.monotonic()
        self.uploads = {key: u for key, u in self.uploads.items() if now - u.touched < 7200}

    def chunk(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._expire()
        key = str(payload.get("upload", ""))
        if payload.get("release") is True:
            self.uploads.pop(key, None)
            return {"released": True}
        total, offset = payload.get("total"), payload.get("offset")
        if type(total) is not int or not 0 < total <= MAX_BYTES:
            raise ValueError("CSV 不能为空，每份最大 16 MiB")
        data = base64.b64decode(payload["content_base64"], validate=True)
        if (
            not data
            or len(data) > 2 * 1024 * 1024
            or type(offset) is not int
            or offset + len(data) > total
        ):
            raise ValueError("CSV 分块大小或偏移无效")
        if not key and offset == 0:
            if (
                len(self.uploads) >= 32
                or total + sum(u.total for u in self.uploads.values()) > 64 * 1024 * 1024
            ):
                raise ValueError("临时文件上限为 32 份、64 MiB，请先移除不用的文件")
            name = str(payload["filename"]).replace("\\", "/").split("/")[-1]
            if len(name) > 255 or not name.lower().endswith(".csv") or not name.isprintable():
                raise ValueError("请选择 .csv 文件，ZIP 模板请先解压")
            key = uuid4().hex
            self.uploads[key] = Upload(name, total)
        item = self.uploads.get(key)
        if not item or len(item.data) != offset or total != item.total:
            raise ValueError("临时文件已失效或分块顺序错误，请重新选择")
        item.touched = time.monotonic()
        item.data.extend(data)
        result: dict[str, Any] = {"upload": key, "size": len(item.data), "filename": item.filename}
        if len(item.data) == item.total:
            try:
                header = next(
                    csv.reader(
                        io.StringIO(item.data[:16384].decode("utf-8-sig", errors="replace")),
                        strict=True,
                    ),
                    [],
                )
            except csv.Error:
                header = []
            result.update(sha256=sha256(item.data).hexdigest(), headings=header)
        return result

    def bind(self, payload: dict[str, Any], models: set[str]) -> dict[str, Document]:
        self._expire()
        rows = payload.get("manual_files")
        if (
            payload.get("manual") is not None
            or not isinstance(rows, list)
            or not models
            or len(rows) != len(models)
        ):
            raise ValueError("每个手动模型需要一份 CSV，不能与旧 JSON 混用")
        documents: dict[str, Document] = {}
        used = set()
        for row in rows:
            b = Binding.model_validate(row)
            if b.model not in models or b.model in documents or b.upload in used:
                raise ValueError("文件须与本次手动模型一一对应")
            item = self.uploads.get(b.upload)
            if not item or len(item.data) != item.total:
                raise ValueError(f"{b.model} 文件已失效或未上传完成，请重新选择")
            item.touched = time.monotonic()
            used.add(b.upload)
            documents[b.model] = Document(b, item.filename, bytes(item.data), self.root)
        return documents


def templates(
    models: Sequence[ModelMetadata], times: tuple[datetime, ...], cancelled: Event
) -> dict[str, str]:
    files = {}
    for meta in models:
        suffix = ""
        if meta.model_id == "nrlmsis21":
            suffix = (
                "-storm"
                if any(
                    r.name == "ap_history" for r in (*meta.required_drivers, *meta.optional_drivers)
                )
                else "-daily"
            )
        name = f"drivers-{meta.model_id}{suffix}.csv"
        files[name] = template(meta, map(stamp, times), cancelled).encode()
    if len(files) == 1:
        name, body = next(iter(files.items()))
    else:
        name = "drivers-templates.zip"
        stream = io.BytesIO()
        with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
            for key, data in files.items():
                check_cancelled(cancelled)
                archive.writestr(key, data)
        body = stream.getvalue()
    check_cancelled(cancelled)
    return {"filename": name, "content_base64": base64.b64encode(body).decode("ascii")}
