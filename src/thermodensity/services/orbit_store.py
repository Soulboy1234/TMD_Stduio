"""Chunked scientific output, file integrity and manifest-first index recovery."""

import json
from hashlib import file_digest
from pathlib import Path
from typing import Any
from uuid import UUID

import h5netcdf
import h5py
import numpy as np

from thermodensity.data.repositories.orbit_runs import OrbitRunRepository
from thermodensity.orbit.ground_track import ground_track
from thermodensity.orbit.propagation import Point

TEXT_KEYS = {"time_utc", "drivers_json", "undefined_reason"}
VECTOR_KEYS = {
    "earth_x_gcrs",
    "earth_y_gcrs",
    "earth_z_gcrs",
    "position_gcrs_m",
    "velocity_gcrs_m_s",
    "position_itrs_m",
    "velocity_itrs_m_s",
    "gravity_m_s2",
    "j2_m_s2",
    "drag_m_s2",
}


def unit(key: str) -> str:
    for suffix, label in [
        ("_kg_m3", "kg m-3"),
        ("_m2_kg", "m2 kg-1"),
        ("_m_s2", "m s-2"),
        ("_m_s", "m s-1"),
        ("_j_kg", "J kg-1"),
        ("_m2", "m2"),
        ("_kg", "kg"),
        ("_deg", "degree"),
        ("_m", "m"),
        ("_s", "s"),
        ("_n", "N"),
    ]:
        if key.endswith(suffix):
            return label
    return "1"


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def write_json(path: Path, value: Any) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, default=str, allow_nan=False)
        stream.write("\n")


class OrbitWriter:
    def __init__(self, path: Path, epoch: str) -> None:
        self.file = h5netcdf.File(path, "w")
        self.file.dimensions = {"sample": None, "component": 3}
        self.file.attrs.update(
            {
                "schema_version": 1,
                "epoch_utc": epoch,
                "reference_frame": "GCRS / ITRS",
                "time_scale": "continuous TAI SI seconds since epoch_utc; labels UTC",
                "missing_reason": "NaN: unavailable optional quantity or undefined singular angle",
                "valid_count": 0,
            }
        )
        self.count = 0

    def append(self, points: list[Point]) -> None:
        if not points:
            return
        if not self.file.variables:
            for key, _value in points[0].items():
                dimensions = ("sample", "component") if key in VECTOR_KEYS else ("sample",)
                variable = self.file.create_variable(
                    key,
                    dimensions,
                    dtype=h5py.string_dtype("utf-8") if key in TEXT_KEYS else "f8",
                    **(
                        {}
                        if key in TEXT_KEYS
                        else {"fillvalue": float("nan"), "compression": "gzip"}
                    ),
                )
                variable.attrs["units"] = "UTC" if key == "time_utc" else unit(key)
                if key in VECTOR_KEYS:
                    variable.attrs["frame"] = "ITRS" if "itrs" in key else "GCRS"
        end = self.count + len(points)
        self.file.resize_dimension("sample", end)
        for key, variable in self.file.variables.items():
            values = [
                point[key] if point[key] is not None else ("" if key in TEXT_KEYS else np.nan)
                for point in points
            ]
            variable[self.count : end] = values
        self.file.flush()
        self.count = end
        self.file.attrs["valid_count"] = self.count
        self.file.flush()

    def close(self) -> None:
        self.file.close()


class OrbitStore:
    def __init__(self, root: Path, repository: OrbitRunRepository) -> None:
        self.root, self.repository = root, repository

    def directory(self, run_id: str) -> Path:
        if str(UUID(run_id)) != run_id:
            raise ValueError("orbit: invalid run ID")
        path = self.root / run_id
        if path.resolve().parent != self.root.resolve() or path.is_symlink():
            raise ValueError("orbit: invalid result path")
        return path

    def manifest(self, run_id: str, *, verify: bool = True) -> dict[str, Any]:
        directory = self.directory(run_id)
        manifest = json.loads((directory / "manifest.json").read_text("utf-8"))
        required = {
            "run_id",
            "name",
            "status",
            "epoch",
            "actual_end",
            "created_at",
            "model",
            "partial",
            "sha256",
        }
        if (
            not isinstance(manifest, dict)
            or not required <= manifest.keys()
            or not isinstance(manifest["sha256"], dict)
        ):
            raise ValueError("orbit: invalid manifest structure")
        if manifest.get("run_id") != run_id:
            raise ValueError("orbit: manifest run ID mismatch")
        if verify:
            for name, digest in manifest["sha256"].items():
                if (
                    not isinstance(name, str)
                    or not isinstance(digest, str)
                    or len(digest) != 64
                    or Path(name).name != name
                    or (directory / name).is_symlink()
                    or sha256(directory / name) != digest
                ):
                    raise ValueError(f"orbit: SHA-256 verification failed for {name}")
        return dict(manifest)

    def recover(self) -> list[str]:
        warnings = []
        if self.root.exists():
            for path in self.root.iterdir():
                if path.name.startswith("."):
                    warnings.append(f"uncommitted partial orbit retained: {path.name}")
                    continue
                try:
                    self.repository.record(self.manifest(path.name))
                except (OSError, ValueError) as error:
                    warnings.append(f"orbit {path.name}: {error}")
        return warnings

    def read(
        self,
        run_id: str,
        *,
        offset: int = 0,
        limit: int = 1000,
        budget: int | None = None,
        start_s: float | None = None,
        end_s: float | None = None,
    ) -> dict[str, Any]:
        manifest = self.manifest(run_id)
        if (
            offset < 0
            or not 1 <= limit <= 10000
            or (budget is not None and not 2 <= budget <= 10000)
        ):
            raise ValueError("orbit: invalid pagination or point budget")
        with h5netcdf.File(self.directory(run_id) / "trajectory.nc", "r") as data:
            count = int(data.attrs["valid_count"])
            if not count:
                raise ValueError("orbit: no accepted trajectory samples")
            times = np.asarray(data.variables["elapsed_s"][:count])
            eligible = np.flatnonzero(
                (times >= (start_s if start_s is not None else -np.inf))
                & (times <= (end_s if end_s is not None else np.inf))
            )
            ground = None
            if budget is not None:
                period_s = manifest.get("diagnostics", {}).get("initial_period_s")
                ground = ground_track(
                    np.asarray(data.variables["longitude_deg"][:count])[eligible],
                    np.asarray(data.variables["latitude_deg"][:count])[eligible],
                    times[eligible],
                    max_gap_s=float(period_s) / 30 if period_s else None,
                )
            selected = eligible[offset : offset + limit] if budget is None else eligible
            if budget is not None and len(selected) > budget:
                # Reserve true endpoints and forcing discontinuities before per-bin extrema.
                mandatory = {int(selected[0]), int(selected[-1])}
                if "input_boundary" in data.variables:
                    flags = np.asarray(data.variables["input_boundary"][:count])
                    mandatory.update(int(i) for i in selected[flags[selected] > 0])
                if len(mandatory) > budget:
                    raise ValueError(
                        "orbit: point budget cannot preserve input boundaries; "
                        "request a smaller time window"
                    )
                chosen = set(mandatory)
                fields = (
                    "altitude_m",
                    "density_kg_m3",
                    "drag_acceleration_m_s2",
                    "semimajor_axis_m",
                    "cd_area_over_mass_m2_kg",
                )
                bins = (budget - len(mandatory)) // (2 * len(fields))
                for key in fields:
                    values = np.asarray(data.variables[key][:count])
                    for group in np.array_split(selected, bins) if bins else ():
                        valid = group[np.isfinite(values[group])]
                        if valid.size:
                            chosen.add(int(valid[np.argmin(values[valid])]))
                            chosen.add(int(valid[np.argmax(values[valid])]))
                remaining = budget - len(chosen)
                if remaining:
                    candidates = [int(i) for i in selected if int(i) not in chosen]
                    chosen.update(
                        candidates[i]
                        for i in np.unique(
                            np.linspace(
                                0, len(candidates) - 1, min(remaining, len(candidates)), dtype=int
                            )
                        )
                    )
                selected = np.array(sorted(chosen))
            columns = {}
            for key, variable in data.variables.items():
                values = np.asarray(variable[selected])
                columns[key] = (
                    [v.decode() if isinstance(v, bytes) else v for v in values]
                    if key in TEXT_KEYS
                    else values
                )
        return {
            "manifest": manifest,
            "total": count,
            "offset": offset,
            "columns": columns,
            "ground_track": ground,
            "display_sampling": "显示抽稀：保留端点、输入边界及分箱极值；原始样本，不插值"
            if budget
            else "raw scientific samples",
        }
