"""Chunked scientific output, file integrity and manifest-first index recovery."""

import json
import re
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import h5netcdf
import h5py
import numpy as np

from thermodensity.core.files import atomic_output, file_sha256
from thermodensity.core.workspace_lock import database_root, workspace_lock
from thermodensity.data.repositories.orbit_runs import OrbitRunRepository
from thermodensity.orbit.ground_track import ground_track
from thermodensity.orbit.naming import simulation_name, storage_name
from thermodensity.orbit.propagation import Point

# Every released v1 writer stores these six files, including partial runs.
ORBIT_INPUTS = frozenset(
    {"request.json", "spacecraft_snapshot.json", "environment_snapshot.json", "eop_snapshot.json"}
)
ORBIT_FILES_V1 = ORBIT_INPUTS | {"trajectory.nc", "diagnostics.json"}


def _scientific_digest(directory: Path, name: str) -> str:
    path = directory / name
    if (
        Path(name).name != name
        or "\\" in name
        or ":" in name
        or path.is_symlink()
        or not path.is_file()
    ):
        raise ValueError(f"orbit: SHA-256 missing or unsafe file: {name}")
    return file_sha256(path)


def orbit_digests(directory: Path, *, calibrated: bool) -> dict[str, str]:
    """Refuse publication if a required scientific file was not produced."""
    required = ORBIT_FILES_V1 | {"calibration.json"} if calibrated else ORBIT_FILES_V1
    return {name: _scientific_digest(directory, name) for name in sorted(required)}


def _verify_scientific_files(directory: Path, manifest: dict[str, Any]) -> None:
    hashes = manifest["sha256"]
    # Accept unversioned copies only when the full v1 evidence is present.
    version = manifest.get("schema_version", 1)
    if type(version) is not int or version != 1:
        raise ValueError("orbit: unsupported manifest schema version")
    missing = ORBIT_FILES_V1 - hashes.keys()
    if missing:
        raise ValueError(f"orbit: SHA-256 缺少必要摘要：{', '.join(sorted(missing))}")
    for name, digest in hashes.items():
        if (
            not isinstance(digest, str)
            or not re.fullmatch("[0-9a-f]{64}", digest)
            or _scientific_digest(directory, name) != digest
        ):
            raise ValueError(f"orbit: SHA-256 verification failed for {name}")
    spacecraft = json.loads((directory / "spacecraft_snapshot.json").read_text("utf-8"))
    if not isinstance(spacecraft, dict):
        raise ValueError("orbit: invalid spacecraft snapshot")
    if "calibration.json" not in hashes and (
        spacecraft.get("calibration") is not None or (directory / "calibration.json").exists()
    ):
        raise ValueError("orbit: SHA-256 缺少必要摘要：calibration.json")


def read_orbit_manifest(directory: Path, run_id: str, *, verify: bool = True) -> dict[str, Any]:
    """Check the same on-disk evidence before publication and on every scientific read."""
    source = directory / "manifest.json"
    if source.is_symlink():
        raise ValueError("orbit: invalid manifest path")
    manifest = json.loads(source.read_text("utf-8"))
    required = {
        "run_id",
        "name",
        "status",
        "epoch",
        "actual_end",
        "created_at",
        "model",
        "partial",
    }
    if not isinstance(manifest, dict) or not required <= manifest.keys():
        raise ValueError("orbit: invalid manifest structure")
    if manifest.get("run_id") != run_id:
        raise ValueError("orbit: manifest run ID mismatch")
    if not isinstance(manifest.get("sha256"), dict):
        raise ValueError("orbit: SHA-256 缺少有效的摘要表")
    if verify:
        _verify_scientific_files(directory, manifest)
    return dict(manifest)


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


def track_page(columns: dict[str, Any], count: int, offset: int) -> dict[str, Any]:
    """Slice raw display coordinates in memory or on disk, before any decimation."""
    if not 0 <= offset < count:
        raise ValueError("轨道点偏移超出有效范围")
    stop = min(count, offset + 10000)
    return {
        "total": count,
        "offset": offset,
        "columns": {key: values[offset:stop] for key, values in columns.items()},
    }


POINT_LOSSES = {
    "cumulative_semimajor_drop_m": "total_semimajor_change_m",
    "cumulative_altitude_drop_m": "altitude_m",
    "cumulative_drag_semimajor_drop_m": "drag_semimajor_change_m",
}


def point_losses(columns: dict[str, Any], initial_height: float) -> dict[str, Any]:
    """Derive signed losses relative to the run epoch, never the start of a display page."""
    return {
        target: (initial_height if source == "altitude_m" else 0.0) - np.asarray(columns[source])
        for target, source in POINT_LOSSES.items()
        if source in columns
    }


def unit(key: str) -> str:
    if key == "time_utc":
        return "UTC"
    for suffix, label in [
        ("_kg_m3", "kg m-3"),
        ("_m2_kg", "m2 kg-1"),
        ("_m_s2", "m s-2"),
        ("_m_s", "m s-1"),
        ("_j_kg", "J kg-1"),
        ("_m2", "m2"),
        ("_kg", "kg"),
        ("_deg", "degree"),
        ("_rad", "rad"),
        ("_m", "m"),
        ("_s", "s"),
        ("_n", "N"),
    ]:
        if key.endswith(suffix):
            return label
    return "1"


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
                variable.attrs["units"] = unit(key)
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


def _display_indices(
    data: h5netcdf.File,
    selected: np.ndarray[Any, Any],
    count: int,
    budget: int | Literal["auto"],
) -> np.ndarray[Any, Any]:
    """Select over the full time window, independent of HTTP page boundaries."""
    target = 3000 if budget == "auto" else budget
    if len(selected) <= target:
        return selected

    mandatory = {int(selected[0]), int(selected[-1])}
    if "input_boundary" in data.variables:
        flags = np.asarray(data.variables["input_boundary"][:count])
        mandatory.update(int(i) for i in selected[flags[selected] > 0])
    if budget == "auto" and len(mandatory) >= target:
        # Dense minute boundaries can exhaust the whole display budget.
        # Keep room for extrema between them, or show all samples if they fit.
        target += len(mandatory)
        if len(selected) <= target:
            return selected
    elif len(mandatory) > target:
        raise ValueError(
            "orbit: point budget cannot preserve input boundaries; request a smaller time window"
        )

    chosen = set(mandatory)
    fields = (
        "altitude_m",
        "density_kg_m3",
        "drag_acceleration_m_s2",
        "semimajor_axis_m",
        "cd_area_over_mass_m2_kg",
    )
    bins = (target - len(mandatory)) // (2 * len(fields))
    for key in fields:
        values = np.asarray(data.variables[key][:count])
        for group in np.array_split(selected, bins) if bins else ():
            valid = group[np.isfinite(values[group])]
            if valid.size:
                chosen.add(int(valid[np.argmin(values[valid])]))
                chosen.add(int(valid[np.argmax(values[valid])]))
    remaining = target - len(chosen)
    if remaining:
        candidates = [int(i) for i in selected if int(i) not in chosen]
        chosen.update(
            candidates[i]
            for i in np.unique(
                np.linspace(0, len(candidates) - 1, min(remaining, len(candidates)), dtype=int)
            )
        )
    return np.array(sorted(chosen))


class OrbitStore:
    def __init__(self, root: Path, repository: OrbitRunRepository) -> None:
        self.root, self.repository = root, repository

    def directory(self, run_id: str) -> Path:
        if str(UUID(run_id)) != run_id:
            raise ValueError("orbit: invalid run ID")
        if self.repository.is_purged(run_id):
            raise ValueError("轨道结果已彻底删除，无法打开或恢复")
        matches = list(self.root.glob(f"*__{run_id}")) if self.root.exists() else []
        legacy = self.root / run_id
        if legacy.exists():
            matches.append(legacy)
        if len(matches) > 1:
            raise ValueError("orbit: duplicate result ID directories")
        path = matches[0] if matches else legacy
        if path.resolve().parent != self.root.resolve() or path.is_symlink():
            raise ValueError("orbit: invalid result path")
        return path

    def manifest(self, run_id: str, *, verify: bool = True) -> dict[str, Any]:
        directory = self.directory(run_id)
        manifest = read_orbit_manifest(directory, run_id, verify=verify)
        presentation = directory / "display.json"
        if presentation.is_symlink():
            raise ValueError("orbit: invalid presentation path")
        if presentation.exists():
            display = json.loads(presentation.read_text("utf-8"))
            manifest["name"] = simulation_name(display["name"])
        manifest["storage_name"] = storage_name(manifest)
        return dict(manifest)

    def rename(self, run_id: str, name: str) -> dict[str, Any]:
        name = simulation_name(name)
        with workspace_lock(database_root(self.repository.database_path)):
            manifest = self.manifest(run_id)
            old = self.directory(run_id)
            display = old / "display.json"
            previous = display.read_bytes() if display.exists() else None
            manifest.update(name=name)
            manifest["storage_name"] = storage_name(manifest)
            target = self.root / f"{manifest['storage_name']}__{run_id}"
            try:
                with atomic_output(display) as temporary:
                    temporary.write_text(json.dumps({"name": name}, ensure_ascii=False), "utf-8")
                if old != target:
                    if target.exists():
                        raise ValueError("orbit: result directory already exists")
                    old.rename(target)
                self.repository.update_display(manifest)
            except BaseException:
                if target != old and target.exists() and not old.exists():
                    target.rename(old)
                if previous is None:
                    display.unlink(missing_ok=True)
                else:
                    with atomic_output(display) as temporary:
                        temporary.write_bytes(previous)
                raise
        return manifest

    def recover(self) -> list[str]:
        warnings = []
        if self.root.exists():
            for path in self.root.iterdir():
                if path.name.startswith("."):
                    warnings.append(f"uncommitted partial orbit retained: {path.name}")
                    continue
                try:
                    run_id = str(UUID(path.name.rsplit("__", 1)[-1]))
                    manifest = self.manifest(run_id)
                    self.repository.record(manifest)
                    self.repository.update_display(manifest)
                except (OSError, ValueError, KeyError, TypeError) as error:
                    warnings.append(f"orbit {path.name}: {error}")
        return warnings

    def track_points(self, run_id: str, offset: int) -> dict[str, Any]:
        self.manifest(run_id)
        keys = ("elapsed_s", "longitude_deg", "latitude_deg", "position_itrs_m", "position_gcrs_m")
        with h5netcdf.File(self.directory(run_id) / "trajectory.nc", "r") as data:
            return track_page(
                {key: data.variables[key] for key in keys}, int(data.attrs["valid_count"]), offset
            )

    def read(
        self,
        run_id: str,
        *,
        offset: int = 0,
        limit: int = 1000,
        budget: int | Literal["auto"] | None = None,
        start_s: float | None = None,
        end_s: float | None = None,
        recent_at_s: float | None = None,
    ) -> dict[str, Any]:
        manifest = self.manifest(run_id)
        if (
            offset < 0
            or not 1 <= limit <= 10000
            or (isinstance(budget, int) and not 2 <= budget <= 10000)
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
            page: dict[str, int | None] = {}
            if recent_at_s is not None:
                if (
                    budget is not None
                    or not np.isfinite(recent_at_s)
                    or not times[0] <= recent_at_s <= times[-1]
                ):
                    raise ValueError("orbit: invalid raw trajectory window")
                at = int(np.searchsorted(times, recent_at_s))
                if at > 0 and recent_at_s - times[at - 1] <= times[at] - recent_at_s:
                    at -= 1
                stop = min(count, max(100, at + 1))
                start = max(0, stop - 100)
                eligible = np.arange(start, stop)
                offset, limit = 0, 100
                page = {"start_index": start, "stop_index": stop, "cursor_index": at - start}
            ground = None
            if budget is not None and (budget != "auto" or offset == 0):
                period_s = manifest.get("diagnostics", {}).get("initial_period_s")
                ground = ground_track(
                    np.asarray(data.variables["longitude_deg"][:count])[eligible],
                    np.asarray(data.variables["latitude_deg"][:count])[eligible],
                    times[eligible],
                    max_gap_s=float(period_s) / 30 if period_s else None,
                )
            selected = eligible
            sampling = "raw scientific samples"
            if budget is not None:
                selected = _display_indices(data, eligible, count, budget)
                sampling = (
                    "全部原始样本，未抽稀"
                    if len(selected) == len(eligible)
                    else "显示抽稀：保留端点、输入边界及分箱极值；原始样本，不插值"
                )
            if budget == "auto":
                page["next_offset"] = offset + limit if offset + limit < len(selected) else None
            if budget is None or budget == "auto":
                selected = selected[offset : offset + limit]
            columns = {}
            for key, variable in data.variables.items():
                values = np.asarray(variable[selected])
                columns[key] = (
                    [v.decode() if isinstance(v, bytes) else v for v in values]
                    if key in TEXT_KEYS
                    else values
                )
            columns.update(point_losses(columns, float(data.variables["altitude_m"][0])))
        return {
            "manifest": manifest,
            "total": count,
            "offset": offset,
            "columns": columns,
            **page,
            "ground_track": ground,
            "display_sampling": sampling,
        }
