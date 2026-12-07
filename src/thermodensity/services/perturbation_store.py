"""Persist computed Δρ records under the active data root.

A perturbation is a derived quantity: it belongs to one source run and one
quiet-reference run, and its array is only meaningful on the exact UTC axis and
space coordinates that produced it. The store keeps a JSON manifest with those
run IDs, the constants actually used, the summary statistics and a fingerprint
of the coordinates, next to an ``.npy`` array of Δρ. Loading recomputes the
fingerprint from the field being displayed, so a record is never applied to a
different run, grid or time axis. Corrupt or mismatched files return a problem
string instead of being silently ignored.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

import numpy as np

from thermodensity.core.schemas import DensityField, FloatArray
from thermodensity.data.types import parse_utc
from thermodensity.services.perturbation_service import PerturbationStats, ReferenceInput

STORE_VERSION = 1
PerturbationKind = Literal["series", "section"]


@dataclass(frozen=True)
class StoredPerturbation:
    """One saved Δρ record, independent of the field used to redraw it."""

    model_id: str
    model_name: str
    source_run_id: str
    reference_run_id: str | None
    kind: PerturbationKind
    delta: FloatArray
    inputs: tuple[ReferenceInput, ...]
    stats: PerturbationStats
    created_at: datetime
    axis: str | None = None
    fixed: float | None = None
    resolution_deg: int | None = None

    @property
    def shape(self) -> tuple[int, ...]:
        return tuple(self.delta.shape)

    def payload(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "model_name": self.model_name,
            "source_run_id": self.source_run_id,
            "reference_run_id": self.reference_run_id,
            "kind": self.kind,
            "created_at": _utc_text(self.created_at),
            "shape": list(self.shape),
            "axis": self.axis,
            "fixed": self.fixed,
            "resolution_deg": self.resolution_deg,
            "stats": asdict(self.stats),
            "inputs": [asdict(item) for item in self.inputs],
        }


@dataclass(frozen=True)
class LoadOutcome:
    """A record plus the reason it could not be used, when applicable."""

    record: StoredPerturbation | None = None
    problem: str | None = None


def _utc_text(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _record_key(source_run_id: str, model_id: str, kind: PerturbationKind) -> str:
    digest = hashlib.sha256(f"{source_run_id}\x00{model_id}\x00{kind}".encode())
    return digest.hexdigest()[:32]


def _update_coordinates(digest: Any, field: DensityField) -> None:
    """Hash the exact UTC axis and coordinates the delta belongs to."""
    request = field.request
    digest.update(str(request.shape).encode("ascii"))
    for name in ("time_utc", "altitude_km", "latitude_deg", "longitude_deg"):
        values = np.asarray(getattr(request, name))
        if values.dtype == object:
            for moment in values.ravel():
                digest.update(moment.isoformat().encode("ascii"))
                digest.update(b"\n")
        else:
            digest.update(np.ascontiguousarray(values, dtype="<f8").tobytes())


def fingerprint(
    field: DensityField,
    kind: PerturbationKind,
    *,
    axis: str | None = None,
    fixed: float | None = None,
    resolution_deg: int | None = None,
) -> str:
    """Identity of the result a Δρ array was computed on.

    Includes the model, result kind, coordinates and, for sections, the axis,
    fixed line and resolution. Changing any of them invalidates the record.
    """
    digest = hashlib.sha256()
    digest.update(field.model_id.encode("utf-8"))
    digest.update(b"\x00")
    digest.update(kind.encode("ascii"))
    digest.update(b"\x00")
    _update_coordinates(digest, field)
    if kind == "section":
        digest.update(str(axis).encode("ascii"))
        digest.update(b"\x00")
        digest.update(("" if fixed is None else f"{float(fixed):.17g}").encode("ascii"))
        digest.update(b"\x00")
        digest.update(str(resolution_deg).encode("ascii"))
    return digest.hexdigest()


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class PerturbationStore:
    """One directory of manifests and Δρ arrays, created lazily on first save."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def _manifest_path(self, key: str) -> Path:
        return self.directory / f"{key}.json"

    def _array_path(self, key: str) -> Path:
        return self.directory / f"{key}.npy"

    def exists(self, field: DensityField, kind: PerturbationKind) -> bool:
        if not field.run_id:
            return False
        key = _record_key(field.run_id, field.model_id, kind)
        return self._manifest_path(key).is_file()

    def save(
        self,
        field: DensityField,
        *,
        kind: PerturbationKind,
        delta: FloatArray,
        inputs: tuple[ReferenceInput, ...],
        stats: PerturbationStats,
        reference_run_id: str | None,
        axis: str | None = None,
        fixed: float | None = None,
        resolution_deg: int | None = None,
    ) -> StoredPerturbation:
        """Write one record atomically, replacing a previous Δρ for the same run.

        The array is written first and the manifest second, so a reader never
        sees a manifest that points at missing bytes. Both files are replaced
        through ``os.replace`` on the same directory.
        """
        if not field.run_id:
            raise ValueError("结果缺少运行 ID，无法保存扰动值")
        values = np.asarray(delta, dtype=np.float64)
        if values.shape != field.request.shape:
            raise ValueError("扰动值数组与当前结果的形状不一致")
        key = _record_key(field.run_id, field.model_id, kind)
        created_at = datetime.now(UTC)
        record = StoredPerturbation(
            model_id=field.model_id,
            model_name=str(field.calculation_metadata.get("model_name", field.model_id)),
            source_run_id=field.run_id,
            reference_run_id=reference_run_id,
            kind=kind,
            delta=values,
            inputs=inputs,
            stats=stats,
            created_at=created_at,
            axis=axis if kind == "section" else None,
            fixed=float(fixed) if kind == "section" and fixed is not None else None,
            resolution_deg=int(resolution_deg)
            if kind == "section" and resolution_deg is not None
            else None,
        )
        self.directory.mkdir(parents=True, exist_ok=True)
        array_path = self._array_path(key)
        array_tmp = array_path.with_name(f"{array_path.name}.tmp")
        manifest_path = self._manifest_path(key)
        manifest_tmp = manifest_path.with_name(f"{manifest_path.name}.tmp")
        try:
            with array_tmp.open("wb") as handle:
                np.save(handle, values, allow_pickle=False)
            os.replace(array_tmp, array_path)
            manifest = {
                "version": STORE_VERSION,
                "key": key,
                **record.payload(),
                "fingerprint": fingerprint(
                    field,
                    kind,
                    axis=record.axis,
                    fixed=record.fixed,
                    resolution_deg=record.resolution_deg,
                ),
                "array": array_path.name,
                "array_sha256": _file_digest(array_path),
                "array_dtype": "float64",
            }
            manifest_tmp.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            os.replace(manifest_tmp, manifest_path)
        except OSError:
            for leftover in (array_tmp, manifest_tmp):
                try:
                    leftover.unlink()
                except OSError:
                    pass
            raise
        return record

    def load(
        self,
        field: DensityField,
        kind: PerturbationKind,
        *,
        axis: str | None = None,
        fixed: float | None = None,
        resolution_deg: int | None = None,
    ) -> LoadOutcome:
        """Read the Δρ saved for this exact run and coordinates, if any."""
        if not field.run_id:
            return LoadOutcome(problem="结果缺少运行 ID，无法查找已保存的扰动值")
        key = _record_key(field.run_id, field.model_id, kind)
        manifest_path = self._manifest_path(key)
        if not manifest_path.is_file():
            return LoadOutcome()
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("manifest 不是对象")
            if int(payload["version"]) != STORE_VERSION:
                raise ValueError(f"版本 {payload['version']} 不受支持")
            if str(payload["key"]) != key:
                raise ValueError("记录键不匹配")
            if str(payload["kind"]) != kind:
                raise ValueError("结果类型不匹配")
            expected = fingerprint(
                field, kind, axis=axis, fixed=fixed, resolution_deg=resolution_deg
            )
            if str(payload["fingerprint"]) != expected:
                return LoadOutcome(problem="已保存的扰动值与当前结果的时间轴或坐标不一致，未使用")
            array_name = str(payload["array"])
            if Path(array_name).name != array_name:
                raise ValueError("数组文件名无效")
            array_path = self.directory / array_name
            if not array_path.is_file():
                raise ValueError(f"数组文件缺失：{array_name}")
            if _file_digest(array_path) != str(payload["array_sha256"]):
                raise ValueError(f"数组校验失败：{array_name}")
            with array_path.open("rb") as handle:
                values = cast(FloatArray, np.load(handle, allow_pickle=False))
            if values.dtype != np.float64:
                raise ValueError(f"数组类型为 {values.dtype}，应为 float64")
            if values.shape != field.request.shape:
                raise ValueError("扰动值数组与当前结果的形状不一致")
            values.setflags(write=False)
            inputs = tuple(
                ReferenceInput(**cast(dict[str, Any], item))
                for item in cast(list[Any], payload["inputs"])
            )
            stats = PerturbationStats(**cast(dict[str, Any], payload["stats"]))
            record = StoredPerturbation(
                model_id=str(payload["model_id"]),
                model_name=str(payload["model_name"]),
                source_run_id=str(payload["source_run_id"]),
                reference_run_id=cast(str | None, payload.get("reference_run_id")),
                kind=kind,
                delta=values,
                inputs=inputs,
                stats=stats,
                created_at=parse_utc(str(payload["created_at"])),
                axis=cast(str | None, payload.get("axis")),
                fixed=cast(float | None, payload.get("fixed")),
                resolution_deg=cast(int | None, payload.get("resolution_deg")),
            )
        except (OSError, ValueError, KeyError, TypeError) as error:
            return LoadOutcome(problem=f"已保存的扰动值无法读取：{error}")
        return LoadOutcome(record=record)
