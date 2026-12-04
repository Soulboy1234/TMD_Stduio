"""Atomic, validated cache of finished grid arrays and their run identities."""

import json
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import UUID
from zipfile import BadZipFile

import numpy as np

from thermodensity.compute.grid_runner import assemble_field
from thermodensity.core.files import atomic_output, file_sha256
from thermodensity.core.grid import GridRequest
from thermodensity.core.result import encode_json, field_outputs, result_hash
from thermodensity.core.schemas import DensityField, DriverInterpolation
from thermodensity.models.base import ResolvedDrivers

logger = logging.getLogger(__name__)
_CACHE_SCHEMA = 1


def cache_key(request: GridRequest, drivers: ResolvedDrivers, engine: dict[str, object]) -> str:
    inputs = [
        {
            "parameter": trace.parameter,
            "unit": trace.unit,
            "values": drivers.values[trace.parameter].tolist(),
            "time_tags": trace.time_tags.tolist(),
            "sources": [asdict(source) for source in trace.sources],
            "method": trace.method,
        }
        for trace in sorted(drivers.provenance, key=lambda item: item.parameter)
    ]
    signature = {
        "schema": _CACHE_SCHEMA,
        "time_utc": request.time_utc,
        "altitude_km": request.altitude_km,
        "grid": request.grid.description(),
        "options": dict(request.model_options),
        "quality_policy": asdict(request.quality_policy),
        "mode": drivers.mode,
        "provider": drivers.provider_id,
        "provenance_status": drivers.provenance_status,
        "drivers": inputs,
        "engine": engine,
    }
    # 默认阶梯驱动保持旧键，避免为既有缓存制造无意义的新条目。
    if request.driver_interpolation != DriverInterpolation.STEP:
        signature["driver_interpolation"] = request.driver_interpolation
    return sha256(encode_json(signature).encode()).hexdigest()


@dataclass(frozen=True)
class CacheEntry:
    field: DensityField
    owner_id: str
    path: Path
    sha256: str
    result_hash: str


class GridCache:
    def __init__(self, directory: Path) -> None:
        self.directory = directory.resolve()

    def discard_staging(self) -> None:
        for path in self.directory.glob(".thermodensity-grid-*.tmp"):
            if path.is_file() and not path.is_symlink():
                path.unlink()

    def load(
        self,
        key: str,
        request: GridRequest,
        model_version: str,
        drivers: ResolvedDrivers,
        run_id: str,
        artifact_path: Path | None = None,
    ) -> CacheEntry | None:
        paths: tuple[Path, ...]
        if artifact_path is not None:
            candidate = artifact_path.resolve()
            if candidate.parent != self.directory:
                logger.warning(
                    "Ignoring grid cache outside its directory", extra={"task_id": run_id}
                )
                return None
            paths = (candidate,)
        else:
            legacy = self.directory / f"{key}.npz"
            immutable = sorted(
                self.directory.glob(f"{key}-*.npz"),
                key=lambda path: path.stat().st_mtime_ns,
                reverse=True,
            )
            paths = (*immutable, legacy)
        for path in paths:
            try:
                with path.open("rb") as stream, np.load(stream, allow_pickle=False) as loaded:
                    manifest = json.loads(loaded["manifest"].item())
                    if manifest["schema"] != _CACHE_SCHEMA or manifest["key"] != key:
                        raise ValueError("cache identity does not match")
                    owner = str(UUID(manifest["run_id"]))
                    outputs = {
                        name.removeprefix("field_"): loaded[name]
                        for name in loaded.files
                        if name.startswith("field_")
                    }
                    field = assemble_field(request, model_version, outputs, drivers)
                    digest = result_hash(field)
                    if digest != manifest["result_hash"]:
                        raise ValueError("numeric result checksum does not match")
                    field = replace(field, calculation_metadata=manifest["calculation_metadata"])
                    return CacheEntry(field, owner, path, file_sha256(path), digest)
            except FileNotFoundError:
                continue
            except (
                AttributeError,
                KeyError,
                OSError,
                ValueError,
                EOFError,
                TypeError,
                BadZipFile,
            ) as error:
                logger.warning("Ignoring invalid grid cache: %s", error, extra={"task_id": run_id})
        return None

    def publish(
        self, key: str, run_id: str, field: DensityField, check_cancelled: Callable[[], None]
    ) -> CacheEntry:
        path = self.directory / f"{key}-{run_id}.npz"
        digest = result_hash(field)
        manifest = encode_json(
            {
                "schema": _CACHE_SCHEMA,
                "key": key,
                "run_id": run_id,
                "result_hash": digest,
                "calculation_metadata": dict(field.calculation_metadata),
            }
        )
        with atomic_output(path, prefix=".thermodensity-grid-") as temporary:
            with temporary.open("wb") as stream:
                arrays: dict[str, Any] = {
                    f"field_{name}": values for name, values in field_outputs(field).items()
                }
                np.savez_compressed(stream, allow_pickle=False, manifest=manifest, **arrays)
            checksum = file_sha256(temporary)
            check_cancelled()
        return CacheEntry(field, run_id, path, checksum, digest)
