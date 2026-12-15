"""Local immutable orbit inputs. Only opaque IDs, never arbitrary server paths."""

import base64
import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from dataclasses import field as datafield
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from threading import Event
from typing import Any
from uuid import uuid4

from thermodensity.core.files import atomic_output
from thermodensity.core.workspace_lock import workspace_lock
from thermodensity.orbit.gravity_field import EGM96_SHA256, Harmonics, egm96
from thermodensity.orbit.observed_density import DensitySeries
from thermodensity.orbit.reference_orbit import ReferenceOrbit, Table, check, parse_sp3, read_table
from thermodensity.orbit.schemas import EopConfig, Forces, OrbitSeries

MAX_BYTES = 128 * 1024 * 1024


@dataclass
class _Batch:
    references: dict[OrbitSeries, ReferenceOrbit] = datafield(default_factory=dict)
    density: dict[OrbitSeries, Table] = datafield(default_factory=dict)
    fields: dict[tuple[str, int], Harmonics] = datafield(default_factory=dict)


class OrbitAssets:
    def __init__(self, root: Path):
        self._batch: ContextVar[_Batch | None] = ContextVar("orbit_batch", default=None)
        self.workspace = root
        self.root = root / "orbit_inputs"

    @contextmanager
    def batch(self) -> Iterator[None]:
        """Keep parsed, verified inputs only within one validation job."""
        token = self._batch.set(_Batch())
        try:
            yield
        finally:
            self._batch.reset(token)

    def _path(self, key: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{64}|upload-[a-f0-9]{32}", key):
            raise ValueError("轨道输入 ID 格式错误")
        path = self.root / key
        if self.root.is_symlink() or path.is_symlink():
            raise ValueError("轨道输入不能使用符号链接")
        return path

    def chunk(self, payload: dict[str, Any]) -> dict[str, Any]:
        raw = base64.b64decode(payload["content_base64"], validate=True)
        if not 0 < len(raw) <= 3 * 1024 * 1024:
            raise ValueError("单块输入需在 1 B 至 3 MiB 之间")
        offset = int(payload["offset"])
        token = str(payload["upload"]) if offset else "upload-" + uuid4().hex
        if not token.startswith("upload-") or offset < 0 or offset + len(raw) > MAX_BYTES:
            raise ValueError("上传无效或超过 128 MiB")
        path = self._path(token)
        with workspace_lock(self.workspace):
            self.root.mkdir(exist_ok=True, parents=True)
            if offset and (not path.is_file() or path.stat().st_size != offset):
                raise ValueError("分块上传顺序错误，请重新选择文件")
            with path.open("ab" if offset else "xb") as stream:
                stream.write(raw)
        return {"upload": token, "size": offset + len(raw)}

    def finish(self, token: str, size: int) -> bytes:
        path = self._path(token)
        if not token.startswith("upload-") or not 0 < size <= MAX_BYTES:
            raise ValueError("上传 ID 或长度错误")
        with workspace_lock(self.workspace):
            if not path.is_file() or path.stat().st_size != size:
                raise ValueError("文件上传不完整")
            data = path.read_bytes()
            path.unlink()
        return data

    def put(self, data: bytes) -> str:
        key = sha256(data).hexdigest()
        path = self._path(key)
        if not 0 < len(data) <= MAX_BYTES:
            raise ValueError("文件为空或超过 128 MiB")
        with workspace_lock(self.workspace):
            self.root.mkdir(exist_ok=True, parents=True)
            if not path.exists():
                with atomic_output(path) as tmp:
                    tmp.write_bytes(data)
            elif self.read(key) != data:
                raise ValueError("本地输入损坏")
        return key

    def read(self, key: str) -> bytes:
        path = self._path(key)
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            raise ValueError(f"缺少本地轨道输入 {key}，请重新导入原文件")
        data = path.read_bytes()
        if sha256(data).hexdigest() != key:
            raise ValueError("轨道输入 SHA-256 不匹配")
        return data

    def remember_fit(self, record: dict[str, Any]) -> str:
        key = self.put(json.dumps(record, sort_keys=True, allow_nan=False, default=str).encode())
        summary = {
            "sha256": key,
            "satellite": record["reference"]["satellite"],
            **{k: v for k, v in record["fit"].items() if k != "curve"},
        }
        with workspace_lock(self.workspace):
            with atomic_output(self.root / ("fit-" + key + ".json")) as tmp:
                tmp.write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
        return key

    def fits(self) -> list[dict[str, Any]]:
        if self.root.is_symlink():
            return []
        result = []
        for file in self.root.glob("fit-*.json"):
            if file.is_symlink() or not file.is_file() or file.stat().st_size > 8192:
                continue
            try:
                meta = json.loads(file.read_bytes())
                if (
                    file.name == "fit-" + meta["sha256"] + ".json"
                    and self._path(meta["sha256"]).is_file()
                    and "scale" in meta
                    and "end" in meta
                ):
                    result.append(meta)
            except (OSError, KeyError, TypeError, ValueError):
                continue
        return sorted(result, key=lambda f: str(f["end"]), reverse=True)

    def available_gravity(self) -> str | None:
        # The job revalidates the bytes before using the coefficients.
        path = self.root / EGM96_SHA256
        if not self.root.is_symlink() and not path.is_symlink() and path.is_file():
            return EGM96_SHA256
        return None

    def field(self, forces: Forces) -> Harmonics | None:
        model = forces.egm96
        if not model:
            return None
        batch = self._batch.get()
        key = (model.sha256, model.degree)
        if batch and key in batch.fields:
            return batch.fields[key]
        result = egm96(self.read(model.sha256), model.degree)
        if batch:
            batch.fields[key] = result
        return result

    def reference(self, series: OrbitSeries, cancel: Event) -> ReferenceOrbit:
        check(cancel)
        batch = self._batch.get()
        if batch and series in batch.references:
            return batch.references[series]
        if series.kind == "density":
            raise ValueError("需提供位置和速度参考轨道")
        data = []
        total = 0
        for key in series.files:
            check(cancel)
            data.append(self.read(key))
            total += len(data[-1])
            if total > MAX_BYTES:
                raise ValueError("参考轨道超过 128 MiB")
        table = (
            parse_sp3(data, series.satellite, cancel)
            if series.kind == "sp3"
            else read_table(data[0], "state", cancel)
        )
        result = ReferenceOrbit(series, table)
        if batch:
            batch.references[series] = result
        return result

    def density(
        self, source: OrbitSeries, start: datetime, end: datetime, cancel: Event
    ) -> DensitySeries:
        check(cancel)
        batch = self._batch.get()
        if batch and source in batch.density:
            table = batch.density[source]
        else:
            table = read_table(self.read(source.files[0]), "density", cancel)
            if batch:
                batch.density[source] = table
        return DensitySeries(source, table, start, end)

    def ingest(self, payload: dict[str, Any], cancel: Event) -> dict[str, Any]:
        kind = payload["kind"]
        files = payload["files"]
        if (
            not 1 <= len(files) <= 256
            or (kind != "sp3" and len(files) != 1)
            or sum(int(f["size"]) for f in files) > MAX_BYTES
        ):
            raise ValueError("检查上传文件数和总大小（≤128 MiB）")
        blobs = []
        for item in files:
            check(cancel)
            data = self.finish(str(item["upload"]), int(item["size"]))
            if kind == "gravity":
                egm96(data, 90)
                return {"kind": kind, "sha256": self.put(data)}
            blobs.append(data)
        keys = [sha256(blob).hexdigest() for blob in blobs]
        source = payload["source"].strip()
        if not source:
            raise ValueError("请填写来源与版本")
        if kind == "eop":
            times, v = read_table(data, "eop", cancel)
            if len(times) > 4096:
                raise ValueError("EOP 请截取模拟时段及两边各一日")
            config = EopConfig.model_validate(
                {
                    "mode": "iers",
                    "source": source + " · SHA-256 " + keys[0],
                    "samples": [[t, *row] for t, row in zip(times, v, strict=True)],
                    "predicted": payload.get("predicted", False),
                }
            )
            config.provider()
            self.put(data)
            return {"kind": kind, "eop": config.model_dump(mode="json")}
        desc = OrbitSeries(
            kind=kind,
            files=tuple(keys),
            source=source,
            satellite=payload["satellite"].strip(),
            purpose=payload["purpose"],
            frame=payload.get("frame", "ITRS"),
        )
        if kind == "density":
            times, v = read_table(data, "density", cancel)
            self.put(data)
            env = {
                "kind": "series",
                "source": source,
                "series": desc.model_dump(mode="json"),
                "scenario": "historical" if desc.purpose == "observation" else "hypothetical",
                "valid_start": times[0].isoformat(),
                "valid_end": times[-1].isoformat(),
            }
            return {
                "kind": kind,
                "environment": env,
                "count": len(times),
                "cadence_s": (times[1] - times[0]).total_seconds(),
                "preview": [float(x) for x in v[:: max(1, len(v) // 200), 0]],
            }
        table = (
            parse_sp3(blobs, desc.satellite, cancel)
            if desc.kind == "sp3"
            else read_table(data, "state", cancel)
        )
        result = ReferenceOrbit(desc, table).summary()
        for blob in blobs:
            check(cancel)
            self.put(blob)
        return {"kind": kind, **result}
