"""Read-only orbit evolution comparisons on exact common UTC samples."""

import base64
import csv
import io
from collections.abc import Callable
from hashlib import sha256
from threading import Event, RLock
from typing import Any
from uuid import uuid4

import erfa
import h5netcdf
import numpy as np

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.orbit.comparison import compare_trajectories, longitude_difference
from thermodensity.orbit.ground_track import ground_track
from thermodensity.orbit.spatial_track import spatial_track
from thermodensity.orbit.time_system import utc
from thermodensity.services.orbit_analysis import orbit_averages
from thermodensity.services.orbit_store import OrbitStore, track_page

# The response carries this catalog so labels, units and selectable fields stay together.
QUANTITIES: list[dict[str, Any]] = [
    dict(key=key, label=label, unit=unit, group=group)
    for group, entries in (
        (
            "轨道位置与形状",
            (
                ("altitude_m", "椭球高度演化", "m"),
                ("longitude_deg", "卫星经度 · 东经为正", "°"),
                ("latitude_deg", "卫星纬度 · 北纬为正", "°"),
                ("semimajor_axis_m", "半长轴", "m"),
                ("eccentricity", "偏心率", "1"),
                ("inclination_deg", "轨道倾角", "°"),
                ("raan_deg", "升交点赤经", "°"),
                ("argument_periapsis_deg", "近地点幅角", "°"),
                ("true_anomaly_deg", "真近点角", "°"),
                ("argument_latitude_deg", "纬度幅角（适用时）", "°"),
                ("longitude_periapsis_deg", "近地点经度（适用时）", "°"),
                ("true_longitude_deg", "真经度（适用时）", "°"),
                ("perigee_reference_height_m", "近地点参考高度", "m"),
                ("apogee_reference_height_m", "远地点参考高度", "m"),
                ("period_s", "瞬时周期", "s"),
            ),
        ),
        (
            "密度、阻力与能量",
            (
                ("density_kg_m3", "各自轨道的密度背景", "kg/m³"),
                ("drag_acceleration_m_s2", "阻力加速度", "m/s²"),
                ("drag_force_n", "阻力大小", "N"),
                ("drag_semimajor_change_m", "仅阻力累计半长轴变化", "m"),
                ("total_semimajor_change_m", "总半长轴变化", "m"),
                ("cumulative_drag_delta_v_m_s", "累计阻力 Δv", "m/s"),
                ("drag_work_j_kg", "累计阻力比功", "J/kg"),
                ("specific_energy_j_kg", "轨道比机械能", "J/kg"),
                ("relative_speed_m_s", "相对大气速度", "m/s"),
            ),
        ),
        (
            "卫星参数",
            (
                ("mass_kg", "卫星质量", "kg"),
                ("area_m2", "迎风面积", "m²"),
                ("cd", "阻力系数 Cd", "1"),
                ("cd_area_over_mass_m2_kg", "Cd·面积/质量", "m²/kg"),
            ),
        ),
    )
    for key, label, unit in entries
]
FIELDS = tuple(q["key"] for q in QUANTITIES)
CYCLIC_FIELDS = {
    "longitude_deg",
    "raan_deg",
    "argument_periapsis_deg",
    "true_anomaly_deg",
    "argument_latitude_deg",
    "longitude_periapsis_deg",
    "true_longitude_deg",
}
for quantity in QUANTITIES:
    quantity.update(log=quantity["key"] == "density_kg_m3", wrap=quantity["key"] in CYCLIC_FIELDS)
REFERENCE_FIELDS = ("time_utc", "longitude_deg", "latitude_deg", "altitude_m")


class ComparisonTrackWindows:
    """One immutable, workspace-local common trajectory for windows and raw pages."""

    def __init__(self, store: OrbitStore) -> None:
        self.store = store
        self.lock = RLock()
        self.saved: tuple[str, tuple[str, ...], dict[str, Any], Any] | None = None

    def save(self, runs: tuple[str, ...], columns: dict[str, Any], selected: Any) -> str:
        fields = {"time_utc", "elapsed_s"} | {
            f"{label}_{field}"
            for label in ("a", "b", "reference")
            for field in ("longitude_deg", "latitude_deg", "position_itrs_m")
        }
        token = str(uuid4())
        with self.lock:
            self.saved = token, runs, {k: v for k, v in columns.items() if k in fields}, selected
        return token

    def _source(self, token: str) -> tuple[dict[str, Any], Any]:
        with self.lock:
            saved = self.saved
        if saved is None or saved[0] != token:
            raise ValueError("轨迹数据已失效，请重新执行比较")
        _, runs, columns, selected = saved
        for run in set(runs):
            self.store.manifest(run, verify=False)  # Reject removed source records.
        return columns, selected

    def track_points(self, token: str, offset: int) -> dict[str, Any]:
        columns, _ = self._source(token)
        points = {key: values for key, values in columns.items() if key != "time_utc"}
        return track_page(points, len(columns["elapsed_s"]), offset)

    def read(self, token: str, display_index: int) -> dict[str, Any]:
        columns, selected = self._source(token)
        if not 0 <= display_index < len(selected):
            raise ValueError("比较游标超出有效范围")
        index, count = int(selected[display_index]), len(columns["elapsed_s"])
        stop = min(count, max(100, index + 1))
        start = max(0, stop - 100)
        return {
            "window_id": token,
            "display_index": display_index,
            "start_index": start,
            "stop_index": stop,
            "total": count,
            "cursor_index": index - start,
            "columns": {key: values[start:stop] for key, values in columns.items()},
            "sampling": "连续原始共同 UTC 样本；不使用曲线抽稀点、不插值、不补缺",
        }


def check(cancelled: Event) -> None:
    if cancelled.is_set():
        raise SimulationCancelled("轨道演化比较已取消")


def read_trajectory(store: OrbitStore, run_id: str, cancelled: Event) -> dict[str, Any]:
    keys = ("time_utc", "elapsed_s", "position_gcrs_m", "velocity_gcrs_m_s", *FIELDS)
    parts: dict[str, list[Any]] = {key: [] for key in keys}
    with h5netcdf.File(store.directory(run_id) / "trajectory.nc", "r") as file:
        count = int(file.attrs["valid_count"])
        missing = set(keys) - set(file.variables) - set(FIELDS)
        if missing:
            raise ValueError("轨道比较缺少必要状态列：" + ", ".join(sorted(missing)))
        for offset in range(0, count, 4096):
            check(cancelled)
            for key in keys:
                parts[key].append(
                    np.asarray(file.variables[key][offset : min(count, offset + 4096)])
                    if key in file.variables
                    else np.full(min(4096, count - offset), np.nan)
                )
    if not count:
        raise ValueError("轨道比较：没有已保存的有效样本")
    columns = {key: np.concatenate(value) for key, value in parts.items()}
    columns["time_utc"] = np.asarray(
        [
            utc(value.decode() if isinstance(value, bytes) else str(value)).isoformat()
            for value in columns["time_utc"]
        ]
    )
    return columns


def import_reference(payload: dict[str, Any], cancelled: Event) -> dict[str, Any]:
    """Accept explicit WGS84 ellipsoidal coordinates; never guess frames or units."""
    if not isinstance(payload, dict):
        raise ValueError("参考轨道需要包含来源及 CSV 内容的对象")
    source = payload.get("source", "")
    source = source.strip() if isinstance(source, str) else ""
    kind = payload.get("kind")
    if not source or len(source) > 2000 or kind not in {"observed", "numerical", "synthetic"}:
        raise ValueError("参考轨道需要来源说明及用途（observed / numerical / synthetic）")
    encoded = payload.get("content_base64", "")
    if not isinstance(encoded, str) or len(encoded) > 2_800_000:
        raise ValueError("参考轨道 CSV 最大 2 MiB")
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > 2 * 1024 * 1024:
            raise ValueError("参考轨道 CSV 最大 2 MiB")
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    except (ValueError, UnicodeDecodeError) as error:
        raise ValueError("参考轨道需要有效的 base64 / UTF-8 CSV（最大 2 MiB）") from error
    if reader.fieldnames != list(REFERENCE_FIELDS):
        raise ValueError("参考轨道 CSV 列必须为 time_utc,longitude_deg,latitude_deg,altitude_m")
    rows: list[list[Any]] = []
    for line, row in enumerate(reader, 2):
        if line % 1024 == 0:
            check(cancelled)
        try:
            if None in row or any(value is None or not value.strip() for value in row.values()):
                raise ValueError("missing/extra fields")
            stamp = utc(row["time_utc"])
            lon, lat, altitude = (float(row[key]) for key in REFERENCE_FIELDS[1:])
            if not np.all(np.isfinite([lon, lat, altitude])):
                raise ValueError("require finite coordinates")
            if not -180 <= lon <= 180 or not -90 <= lat <= 90 or altitude <= -6_356_752:
                raise ValueError("invalid WGS84 coordinates")
            if rows and stamp <= utc(rows[-1][0]):
                raise ValueError("UTC must strictly increase without duplicates")
            rows.append([stamp.isoformat(), lon, lat, altitude])
        except (ValueError, TypeError) as error:
            raise ValueError(f"参考轨道 CSV row {line}: {error}") from error
    if not rows:
        raise ValueError("参考轨道 CSV 没有样本")
    return {
        "columns": {
            key: np.asarray([row[i] for row in rows]) for i, key in enumerate(REFERENCE_FIELDS)
        },
        "source": source,
        "kind": kind,
        "sha256": sha256(raw).hexdigest(),
        "samples": len(rows),
        "coordinates": "WGS84 geodetic longitude/latitude (deg), ellipsoidal altitude (m)",
        "verification": "来源及观测属性由用户声明，软件未独立核验；不包含观测不确定度",
    }


def statistics(values: Any) -> dict[str, Any]:
    values = np.asarray(values, dtype=float)
    valid = values[np.isfinite(values)]
    return {
        "valid_samples": len(valid),
        "bias": float(np.mean(valid)) if valid.size else None,
        "rmse": float(np.sqrt(np.mean(valid**2))) if valid.size else None,
        "maximum_absolute": float(np.max(np.abs(valid))) if valid.size else None,
        "final": float(values[-1]) if len(values) and np.isfinite(values[-1]) else None,
    }


def _ecef(columns: dict[str, Any]) -> Any:
    return erfa.gd2gc(
        1,
        np.deg2rad(columns["longitude_deg"]),
        np.deg2rad(columns["latitude_deg"]),
        columns["altitude_m"],
    )


def evolution_comparison(
    store: OrbitStore,
    a_id: str,
    b_id: str,
    a_config: dict[str, Any],
    b_config: dict[str, Any],
    cancelled: Event,
    reference_payload: dict[str, Any] | None = None,
    remember_window: Callable[[dict[str, Any], Any], str] | None = None,
) -> dict[str, Any]:
    check(cancelled)
    manifests = [store.manifest(run_id) for run_id in (a_id, b_id)]
    a, b = (read_trajectory(store, run_id, cancelled) for run_id in (a_id, b_id))
    source_samples = [len(a["time_utc"]), len(b["time_utc"])]
    common, ia, ib = np.intersect1d(a["time_utc"], b["time_utc"], return_indices=True)
    reference = (
        import_reference(reference_payload, cancelled) if reference_payload is not None else None
    )
    if reference:
        common, shared, ir = np.intersect1d(
            common, reference["columns"]["time_utc"], return_indices=True
        )
        ia, ib = ia[shared], ib[shared]
        observed = {key: values[ir] for key, values in reference["columns"].items()}
    if not len(common):
        raise ValueError("没有精确共同 UTC 样本；请统一输出时刻和参考轨道 UTC，不插值、不外推")
    a = {key: values[ia] for key, values in a.items()}
    b = {key: values[ib] for key, values in b.items()}
    check(cancelled)
    columns = compare_trajectories(a, b)
    columns.update({"distance_m": columns["rtn_and_distance_m"][:, 3]})
    for i, name in enumerate(("radial_m", "transverse_m", "normal_m")):
        columns[name] = columns["rtn_and_distance_m"][:, i]
    for key in FIELDS:
        columns[f"a_{key}"], columns[f"b_{key}"] = a[key], b[key]
        columns[f"difference_{key}"] = (
            longitude_difference(a[key], b[key]) if key in CYCLIC_FIELDS else a[key] - b[key]
        )
    metric_keys = [
        "distance_m",
        "difference_altitude_m",
        "difference_longitude_deg",
        "difference_latitude_deg",
        "semimajor_difference_m",
        "radial_m",
        "transverse_m",
        "normal_m",
    ]
    metric_keys.extend(
        f"difference_{key}" for key in FIELDS if f"difference_{key}" not in metric_keys
    )
    metric_keys.extend(("density_difference_kg_m3", "density_ratio"))
    if reference:
        observed_xyz = _ecef(observed)
        for key in REFERENCE_FIELDS[1:]:
            columns[f"reference_{key}"] = observed[key]
        for label, candidate in (("a", a), ("b", b)):
            name = f"{label}_reference_distance_m"
            columns[name] = np.linalg.norm(_ecef(candidate) - observed_xyz, axis=1)
            metric_keys.append(name)
            for key in REFERENCE_FIELDS[1:]:
                name = f"{label}_reference_{key}"
                columns[name] = (
                    longitude_difference(candidate[key], observed[key])
                    if key == "longitude_deg"
                    else candidate[key] - observed[key]
                )
                metric_keys.append(name)
    # Build maps before curve decimation. Only common original UTC nodes participate;
    # each path is simplified independently of scalar extrema, never reconstructed.
    periods = [m.get("diagnostics", {}).get("initial_period_s") for m in manifests]
    max_gaps = [float(p) / 30 if p else None for p in periods]
    tracks, spatial_tracks, track_gaps = {}, {}, {}
    for label, candidate, gap in (("a", a, max_gaps[0]), ("b", b, max_gaps[1])):
        check(cancelled)
        tracks[label] = ground_track(
            candidate["longitude_deg"], candidate["latitude_deg"], a["elapsed_s"], max_gap_s=gap
        )
        columns[f"{label}_position_itrs_m"] = _ecef(candidate)
        spatial_tracks[label] = spatial_track(
            columns[f"{label}_position_itrs_m"], a["elapsed_s"], gap, cancelled
        )
        track_gaps[label] = gap
    if reference:
        check(cancelled)
        reference_gap = min((g for g in max_gaps if g is not None), default=None)
        tracks["reference"] = ground_track(
            observed["longitude_deg"],
            observed["latitude_deg"],
            a["elapsed_s"],
            max_gap_s=reference_gap,
        )
        columns["reference_position_itrs_m"] = observed_xyz
        spatial_tracks["reference"] = spatial_track(
            observed_xyz, a["elapsed_s"], reference_gap, cancelled
        )
        track_gaps["reference"] = reference_gap
    averages = {}
    for label, run_id, candidate in (("a", a_id, a), ("b", b_id, b)):
        check(cancelled)
        analysis = orbit_averages(store, run_id, cancelled)
        # Use each run's own full-circle UTC and intervals. Never subtract averages
        # from different revolution boundaries or interpolate onto common samples.
        offset = float(a["elapsed_s"][0] - candidate["elapsed_s"][0])
        averages[label] = {
            **{key: value for key, value in analysis.items() if key != "daily"},
            "axis_epoch_utc": manifests[0]["epoch"],
            "elapsed_offset_s": offset,
            "rows": [
                {
                    **row,
                    "elapsed_s": row["elapsed_s"] + offset,
                    "start_s": row["start_s"] + offset,
                    "end_s": row["end_s"] + offset,
                }
                for row in analysis["rows"]
                if row["complete"]
                and row["start_utc"] >= common[0]
                and row["end_utc"] <= common[-1]
            ],
        }
    controls = [
        key
        for key in (
            "initial_state",
            "spacecraft",
            "forces",
            "integration",
            "eop",
            "environment",
            "end",
            "output_step_s",
            "stop_altitude_km",
        )
        if a_config[key] != b_config[key]
    ]
    confounders = [key for key in controls if key != "environment"]
    # A and B may also originate from different solver/code versions.
    for key in ("constants", "versions", "code_revision", "code_sha256"):
        if manifests[0].get(key) != manifests[1].get(key):
            confounders.append(key)
    warnings = ["模型间轨道差异不是真实轨道误差；沿各自轨道的密度差同时包含取样位置变化。"]
    if confounders:
        warnings.append("控制条件不一致，不能将差异单独归因于密度背景：" + "、".join(confounders))
    if a_id == b_id:
        warnings.append("A 与 B 为同一条记录；模型间差异为零，可用于单条轨道的参考评估。")
    if any(m["partial"] for m in manifests):
        warnings.append("包含未完成/停止结果，只评估已保存的共同 UTC 区间。")
    # Configuration metadata can differ even when neither trajectory
    # experiences a different density. Require evidence on the common nodes.
    drag = [config["forces"]["drag"] for config in (a_config, b_config)]
    density_effect_limit = None
    if not any(drag):
        density_effect_limit = "两条记录均关闭阻力，密度背景未参与轨道传播。"
    elif not all(drag):
        density_effect_limit = "其中一条记录关闭阻力，未计算沿轨密度，力模型不一致。"
    elif "environment" in controls:
        density_difference = columns["density_difference_kg_m3"]
        different = np.isfinite(density_difference) & (density_difference != 0)
        response = (a["cd_area_over_mass_m2_kg"] > 0) & (b["cd_area_over_mass_m2_kg"] > 0)
        if not np.any(different):
            density_effect_limit = "环境配置不同，但共同样本中未确认沿轨密度差异。"
        elif not np.any(different & response):
            density_effect_limit = "密度不同的共同样本未同时具备非零气动响应，不能据此归因。"
    if density_effect_limit:
        warnings.append(density_effect_limit)
    if len(common) < 2:
        warnings.append("仅一个共同 UTC 样本，无法反映轨道演化趋势。")
    metrics = {key: statistics(columns[key]) for key in metric_keys}
    # Preserve extrema of every displayed curve as well as endpoints. Calculations above
    # always use all common saved samples; downsampling only bounds the display payload.
    indices = {0, len(common) - 1}
    curves = [
        values for values in columns.values() if values.ndim == 1 and values.dtype.kind in "fi"
    ]
    for bucket in np.array_split(np.arange(len(common)), min(len(common), 50)):
        check(cancelled)
        indices.update((int(bucket[0]), int(bucket[-1])))
        for values in curves:
            valid = bucket[np.isfinite(values[bucket])]
            if valid.size:
                indices.update(
                    (int(valid[np.argmin(values[valid])]), int(valid[np.argmax(values[valid])]))
                )
    selected = np.asarray(sorted(indices))
    breaks = {}
    for key, values in columns.items():
        if values.ndim != 1 or values.dtype.kind not in "fi":
            continue
        # Carry hidden missing common samples and longitude wraps into
        # display segments. Downsampling must not turn a real gap into a solid line.
        boundaries = ~np.isfinite(values)
        field = key.removeprefix("difference_").removeprefix("a_").removeprefix("b_")
        if key.endswith("longitude_deg") or field in CYCLIC_FIELDS:
            boundaries |= np.r_[False, np.abs(np.diff(values)) > 180]
        cumulative = np.cumsum(boundaries)
        breaks[key] = np.r_[True, np.diff(cumulative[selected]) > 0]
    check(cancelled)
    window_id = remember_window(columns, selected) if remember_window is not None else None
    return {
        "a": a_id,
        "b": b_id,
        "mode": "evolution",
        "direction": "A − B; RTN defined by B GCRS state",
        "runs": [
            {
                "run_id": run_id,
                "name": manifest["name"],
                "model": manifest["model"],
                "model_name": manifest.get("model_name") if uses_drag else "未计算密度",
                "epoch": manifest["epoch"],
                "actual_end": manifest["actual_end"],
                "status": manifest["status"],
                "warnings": manifest.get("warnings", []),
                "trajectory_sha256": manifest["sha256"]["trajectory.nc"],
            }
            for run_id, manifest, uses_drag in zip((a_id, b_id), manifests, drag, strict=True)
        ],
        "shared_samples": len(common),
        "source_samples": source_samples,
        "start_utc": common[0],
        "end_utc": common[-1],
        "maximum_distance_m": metrics["distance_m"]["maximum_absolute"],
        "different_controls": controls,
        "confounding_controls": confounders,
        "density_effect_limit": density_effect_limit,
        "density_only_controls": (
            not confounders
            and "environment" in controls
            and a_id != b_id
            and density_effect_limit is None
        ),
        "partial_inputs": [m["partial"] for m in manifests],
        "metrics": metrics,
        "metric_method": "完整共同 UTC 样本等权统计（非时间加权）：差值 bias=mean(A−B)，"
        "RMSE=sqrt(mean((A−B)²))；密度比的 bias/RMSE 为比值均值/均方根，非残差；"
        "末值缺测保留 null",
        "alignment": "仅精确共同 UTC 原始点；不插值、不外推；经度差归一到 [−180°,180°)，"
        "空间距离由相同时刻的三维位置计算",
        "display_sampling": "分箱保留端点及各曲线极值；统计使用全部共同样本，"
        "显示连线不代表额外传播样本",
        "reference": {key: value for key, value in reference.items() if key != "columns"}
        if reference
        else None,
        "columns": {key: values[selected] for key, values in columns.items()},
        "quantities": QUANTITIES,
        "ground_tracks": tracks,
        "spatial_tracks": spatial_tracks,
        "track_max_gap_s": track_gaps,
        "track_window_id": window_id,
        "averages": averages,
        "breaks": breaks,
        "warnings": warnings,
        "warning": "；".join(warnings),
    }
