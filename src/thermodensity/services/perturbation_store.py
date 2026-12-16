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
import math
import os
import re
from collections.abc import Callable
from contextlib import nullcontext, suppress
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import numpy as np

from thermodensity.core.exceptions import StorageError
from thermodensity.core.files import atomic_output, file_sha256
from thermodensity.core.schemas import DensityField, FloatArray
from thermodensity.core.workspace_lock import workspace_lock
from thermodensity.data.types import parse_utc
from thermodensity.services.perturbation_service import (
    PerturbationStats,
    ReferenceInput,
    validate_saved_tmd_pair,
)

STORE_VERSION = 1
_VERSIONED_ARRAY = re.compile(r"([0-9a-f]{32})\.[0-9a-f]{32}\.npy")
_READ_ERRORS = (OSError, ValueError, KeyError, TypeError, EOFError, OverflowError)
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


def _manifest(path: Path) -> dict[str, Any]:
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("扰动值目录或清单不能是符号链接")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("manifest 不是对象")
    return payload


def perturbation_array(path: Path, payload: dict[str, Any]) -> Path:
    """Resolve only a v1 array owned by this record, including its legacy fixed name."""
    if payload["version"] != STORE_VERSION:
        raise ValueError(f"版本 {payload['version']} 不受支持")
    kind = payload["kind"]
    if kind not in ("series", "section"):
        raise ValueError("结果类型不匹配")
    if not all(isinstance(payload[k], str) and payload[k] for k in ("source_run_id", "model_id")):
        raise ValueError("扰动值来源或模型无效")
    key = _record_key(payload["source_run_id"], payload["model_id"], kind)
    if payload["key"] != key or path.stem != key:
        raise ValueError("记录键不匹配")
    name = payload["array"]
    if not isinstance(name, str) or Path(name).name != name or "\\" in name:
        raise ValueError("数组文件名无效")
    array = path.parent / name
    if array.is_symlink():
        raise ValueError("数组文件名无效")
    if not array.is_file():
        raise ValueError(f"数组文件缺失：{name}")
    match = _VERSIONED_ARRAY.fullmatch(name)
    if name != f"{key}.npy" and (not match or match[1] != key):
        raise ValueError("数组文件名无效")
    if file_sha256(array) != payload["array_sha256"]:
        raise ValueError(f"数组校验失败：{name}")
    return array


def _previous_array(path: Path) -> Path | None:
    # Never infer ownership of a stale, unrelated or corrupt file from a glob.
    with suppress(*_READ_ERRORS):
        return perturbation_array(path, _manifest(path))
    return None


def _read_record(path: Path, payload: dict[str, Any]) -> StoredPerturbation:
    array = perturbation_array(path, payload)
    if not re.fullmatch(r"[0-9a-f]{64}", payload["fingerprint"]):
        raise ValueError("扰动值坐标指纹无效")
    with array.open("rb") as handle:
        if handle.read(6) != b"\x93NUMPY":
            raise ValueError("扰动值不是单个 NPY 数组")
        handle.seek(0)
        values = np.load(handle, allow_pickle=False)
    if values.dtype != np.float64 or payload["array_dtype"] != "float64":
        raise ValueError(f"数组类型为 {values.dtype}，应为 float64")
    if list(values.shape) != payload["shape"]:
        raise ValueError("扰动值数组与清单的形状不一致")
    stats = PerturbationStats(**payload["stats"])
    # Extrema select stored values. Reductions (mean, RMS) can differ in their
    # final bits across NumPy builds; preserve the originating calculation.
    if (
        not np.isfinite(values).all()
        or not all(math.isfinite(value) for value in asdict(stats).values())
        or stats.minimum != values.min()
        or stats.maximum != values.max()
    ):
        raise ValueError("扰动值数组与统计不一致")
    values.setflags(write=False)
    return StoredPerturbation(
        model_id=payload["model_id"],
        model_name=payload["model_name"],
        source_run_id=payload["source_run_id"],
        reference_run_id=payload.get("reference_run_id"),
        kind=payload["kind"],
        delta=values,
        inputs=tuple(ReferenceInput(**item) for item in payload["inputs"]),
        stats=stats,
        created_at=parse_utc(payload["created_at"]),
        axis=payload.get("axis"),
        fixed=payload.get("fixed"),
        resolution_deg=payload.get("resolution_deg"),
    )


def unpublished_perturbation(path: Path) -> bool:
    """Skip uncommitted generations left by a process exit, without deleting files."""
    match = _VERSIONED_ARRAY.fullmatch(path.name)
    if not match:
        return False
    manifest = path.with_name(f"{match[1]}.json")
    with suppress(*_READ_ERRORS):
        return str(_manifest(manifest)["array"]) != path.name
    return not manifest.exists()


def verify_perturbations(directory: Path) -> None:
    """Validate immutable snapshot pairs without writing a lock into the snapshot."""
    for path in directory.glob("*.json"):
        if re.fullmatch("[0-9a-f]{32}", path.stem):
            try:
                _read_record(path, _manifest(path))
            except _READ_ERRORS as error:
                raise StorageError(f"扰动值记录无法读取：{path.name}：{error}") from error


class PerturbationStore:
    """One directory of manifests and Δρ arrays, created lazily on first save."""

    def __init__(
        self,
        directory: Path,
        *,
        reference_lookup: Callable[[str], dict[str, Any] | None] | None = None,
    ) -> None:
        self.directory = directory
        self._reference_lookup = reference_lookup

    def _manifest_path(self, key: str) -> Path:
        return self.directory / f"{key}.json"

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

        Each generation owns its array. Only replacing the v1 manifest commits
        a generation, so a crash on either side leaves one readable pair.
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
        manifest_path = self._manifest_path(key)
        array_path = self.directory / f"{key}.{uuid4().hex}.npy"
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
            "array_dtype": "float64",
        }
        with workspace_lock(self.directory.parent):
            if self.directory.is_symlink() or manifest_path.is_symlink():
                raise ValueError("扰动值目录或清单不能是符号链接")
            if array_path.exists() or array_path.is_symlink():
                raise FileExistsError(array_path)
            previous = _previous_array(manifest_path)
            try:
                with atomic_output(array_path) as temporary, temporary.open("wb") as handle:
                    np.save(handle, values, allow_pickle=False)
                    handle.flush()
                    os.fsync(handle.fileno())
                manifest["array_sha256"] = file_sha256(array_path)
                with atomic_output(manifest_path) as temporary:
                    temporary.write_text(
                        json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                        encoding="utf-8",
                    )
                    with temporary.open("r+b") as stream:
                        os.fsync(stream.fileno())
                    _read_record(manifest_path, _manifest(temporary))
            except BaseException:
                # A failure may also be reported *after* the atomic rename.
                with suppress(*_READ_ERRORS):
                    if (
                        not manifest_path.exists()
                        or _manifest(manifest_path)["array"] != array_path.name
                    ):
                        array_path.unlink(missing_ok=True)
                raise
            if previous is not None:
                with suppress(OSError):
                    previous.unlink(missing_ok=True)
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
            # Writers create the workspace lock before saving. A read-only copy
            # (notably a backup payload) must never acquire a new inventory file.
            root = self.directory.parent
            with workspace_lock(root) if (root / ".thermodensity.lock").exists() else nullcontext():
                payload = _manifest(manifest_path)
                if payload["kind"] != kind:
                    raise ValueError("结果类型不匹配")
                expected = fingerprint(
                    field, kind, axis=axis, fixed=fixed, resolution_deg=resolution_deg
                )
                if payload["fingerprint"] != expected:
                    return LoadOutcome(
                        problem="已保存的扰动值与当前结果的时间轴或坐标不一致，未使用"
                    )
                record = _read_record(manifest_path, payload)
                if record.shape != field.request.shape:
                    raise ValueError("扰动值数组与当前结果的形状不一致")
                if field.model_id == "tmd_resnet":
                    ref_id = record.reference_run_id
                    reference = (
                        self._reference_lookup(ref_id)
                        if self._reference_lookup and isinstance(ref_id, str)
                        else None
                    )
                    validate_saved_tmd_pair(field, reference)
        except (*_READ_ERRORS, StorageError) as error:
            return LoadOutcome(problem=f"已保存的扰动值无法读取：{error}")
        return LoadOutcome(record=record)
