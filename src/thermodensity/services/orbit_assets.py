"""Local immutable orbit inputs. Only opaque IDs, never arbitrary server paths."""

import base64
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from threading import Event
from typing import Any
from uuid import uuid4

from thermodensity.core.files import atomic_output
from thermodensity.core.workspace_lock import workspace_lock
from thermodensity.orbit.gravity_field import Harmonics, egm96
from thermodensity.orbit.observed_density import DensitySeries
from thermodensity.orbit.reference_orbit import ReferenceOrbit, check, parse_sp3, read_table
from thermodensity.orbit.schemas import EopConfig, Forces, OrbitSeries

MAX_BYTES = 128 * 1024 * 1024


class OrbitAssets:
    def __init__(self, root: Path):
        self.workspace = root
        self.root = root / "orbit_inputs"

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

    def field(self, forces: Forces) -> Harmonics | None:
        model = forces.egm96
        return egm96(self.read(model.sha256), model.degree) if model else None

    def reference(self, series: OrbitSeries, cancel: Event) -> ReferenceOrbit:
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
        return ReferenceOrbit(series, table)

    def density(
        self, source: OrbitSeries, start: datetime, end: datetime, cancel: Event
    ) -> DensitySeries:
        table = read_table(self.read(source.files[0]), "density", cancel)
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
        keys = []
        for item in files:
            check(cancel)
            data = self.finish(str(item["upload"]), int(item["size"]))
            if kind == "gravity":
                egm96(data, 90)
                return {"kind": kind, "sha256": self.put(data)}
            keys.append(self.put(data))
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
        return {"kind": kind, **self.reference(desc, cancel).summary()}
