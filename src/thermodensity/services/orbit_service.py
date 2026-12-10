"""Orbit application boundary: preflight, immutable runs, history and result queries."""

import json
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256 as content_hash
from importlib.metadata import version
from pathlib import Path
from threading import Event
from typing import Any
from uuid import uuid4

import erfa
import h5netcdf
import numpy as np

from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.repositories.orbit_runs import OrbitRunRepository
from thermodensity.orbit.atmosphere import ConstantEnvironment, PreparedEnvironment
from thermodensity.orbit.comparison import compare_trajectories
from thermodensity.orbit.constants import EARTH_RADIUS_M, J2, MU
from thermodensity.orbit.elements import period, state_to_elements
from thermodensity.orbit.frames import geodetic, to_itrs
from thermodensity.orbit.naming import storage_name
from thermodensity.orbit.presets import PRESETS, height_elements, preset
from thermodensity.orbit.propagation import OrbitPropagator
from thermodensity.orbit.schemas import (
    EnvironmentConfig,
    EopConfig,
    InitialState,
    OrbitSimulationRequest,
)
from thermodensity.orbit.spacecraft import SpacecraftProvider
from thermodensity.orbit.state import initial_gcrs
from thermodensity.orbit.time_system import OrbitClock
from thermodensity.services.data_service import DataService
from thermodensity.services.model_service import ModelService, _git_commit
from thermodensity.services.orbit_context import observation_context
from thermodensity.services.orbit_store import OrbitStore, OrbitWriter, sha256, write_json


def code_fingerprint() -> str:
    """Content hash includes uncommitted source changes, independent of a Git label."""
    root = Path(__file__).parents[1]
    digest = content_hash()
    for path in sorted(root.rglob("*.py")):
        digest.update(str(path.relative_to(root)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


class OrbitService:
    def __init__(self, models: ModelService, data_root: Path) -> None:
        self.models = models
        self.data_root = data_root
        self.store = OrbitStore(
            data_root / "orbits", OrbitRunRepository(models.history.database_path)
        )
        self.recovery_warnings = self.store.recover()

    def options(self) -> dict[str, Any]:
        return {
            "next_name": self.store.repository.next_name(),
            "templates": [{"id": key, "label": value} for key, value in PRESETS.items()],
            "models": [
                {
                    "id": m.model_id,
                    "name": m.model_name,
                    "version": m.model_version,
                    "status": str(m.status),
                    "license": m.license_status,
                    "validation": m.validation_status,
                    "enabled": m.orbit_supported,
                    "disabled_reason": m.orbit_disabled_reason,
                    "altitude_range_km": m.valid_altitude_range,
                    "model_options": dict(m.model_options),
                    "orbit_model_options": dict(m.orbit_model_options),
                    "warnings": m.orbit_warnings,
                    "drivers": [
                        {
                            "name": r.name,
                            "unit": r.unit,
                            "width": r.width,
                            "minimum": r.minimum,
                            "maximum": r.maximum,
                        }
                        for r in (*m.required_drivers, *m.optional_drivers)
                    ],
                }
                for m in self.models.registry.metadata()
            ],
            "driver_modes": [
                {"id": "manual", "enabled": True},
                {"id": "database", "enabled": True},
                {"id": "automatic", "enabled": True},
            ],
            "warnings": self.recovery_warnings,
            "schema_version": 1,
        }

    def environment_input(
        self, payload: dict[str, Any], content: bytes | None = None
    ) -> dict[str, Any]:
        from thermodensity.services.orbit_inputs import environment_template, import_environment_csv

        metadata = self.models.registry.get(str(payload["model"])).get_metadata()
        if (
            metadata.model_id == "nrlmsis21"
            and dict(payload.get("model_options", ())).get("geomagnetic_activity") == "daily"
        ):
            metadata = replace(metadata, optional_drivers=())
        if content is None:
            return {
                "content": environment_template(
                    metadata, str(payload["start"]), str(payload["end"])
                )
            }
        return {
            "drivers": import_environment_csv(
                content,
                metadata,
                str(payload.get("interpolation", "step")),
                str(payload["source"]),
            )
        }

    def convert(self, payload: dict[str, Any]) -> dict[str, Any]:
        initial = InitialState.model_validate(payload["initial_state"])
        eop = EopConfig.model_validate(payload["eop"]).provider()
        state = initial_gcrs(initial, eop)
        fixed = to_itrs(state, initial.epoch, eop)
        elements = state_to_elements(state)
        lon, lat, height = geodetic(fixed[:3])
        lon_rad, lat_rad = np.deg2rad([lon, lat])
        east = np.array([-np.sin(lon_rad), np.cos(lon_rad), 0.0])
        north = np.array(
            [
                -np.sin(lat_rad) * np.cos(lon_rad),
                -np.sin(lat_rad) * np.sin(lon_rad),
                np.cos(lat_rad),
            ]
        )
        up = np.array(
            [np.cos(lat_rad) * np.cos(lon_rad), np.cos(lat_rad) * np.sin(lon_rad), np.sin(lat_rad)]
        )
        local = np.array([east @ fixed[3:], north @ fixed[3:], up @ fixed[3:]])
        speed = float(np.linalg.norm(local))
        common = {"epoch": initial.epoch.isoformat()}
        representations = {
            "cartesian": {
                **common,
                "mode": "cartesian",
                "frame": "GCRS",
                "position_km": (state[:3] / 1000).tolist(),
                "velocity_km_s": (state[3:] / 1000).tolist(),
            },
            "elements": {
                **common,
                "mode": "elements",
                "a_km": elements.semimajor_axis_m / 1000,
                "e": elements.eccentricity,
                "i_deg": elements.inclination_deg,
                "raan_deg": elements.raan_deg or 0,
                "argp_deg": elements.argument_periapsis_deg
                if elements.argument_periapsis_deg is not None
                else elements.longitude_periapsis_deg or 0,
                "nu_deg": elements.true_anomaly_deg
                if elements.true_anomaly_deg is not None
                else elements.argument_latitude_deg
                if elements.argument_latitude_deg is not None
                else elements.true_longitude_deg or 0,
            },
            "geographic": {
                **common,
                "mode": "geographic",
                "longitude_deg": lon,
                "latitude_deg": lat,
                "altitude_km": height / 1000,
                "speed_km_s": speed / 1000,
                "heading_deg": float(np.rad2deg(np.arctan2(local[0], local[1])) % 360),
                "flight_path_deg": float(
                    np.rad2deg(np.arctan2(local[2], np.linalg.norm(local[:2])))
                ),
                "velocity_kind": "earth_relative",
            },
        }
        return {
            "representations": representations,
            "gcrs_si": state,
            "itrs_si": fixed,
            "geodetic": geodetic(fixed[:3]),
            "elements": asdict(elements),
            "period_s": period(elements.semimajor_axis_m),
            "perigee_reference_height_m": elements.semimajor_axis_m * (1 - elements.eccentricity)
            - EARTH_RADIUS_M,
            "apogee_reference_height_m": elements.semimajor_axis_m * (1 + elements.eccentricity)
            - EARTH_RADIUS_M,
            "eop_mode": eop.mode,
            "mean_reference_height_km": (elements.semimajor_axis_m - EARTH_RADIUS_M) / 1000,
        }

    def initial_preset(self, payload: dict[str, Any]) -> dict[str, Any]:
        from thermodensity.orbit.time_system import utc

        return preset(str(payload["template"]), utc(payload["epoch"]).isoformat())

    def set_mean_height(self, payload: dict[str, Any]) -> dict[str, Any]:
        converted = self.convert(payload["request"])
        initial = converted["representations"]["elements"]
        summary = height_elements(
            float(payload["height_km"]),
            float(initial["e"]),
            sun_sync=bool(payload.get("sun_synchronous", False)),
        )
        initial["a_km"] = summary["a_km"]
        if "i_deg" in summary:
            initial["i_deg"] = summary["i_deg"]
        return {"initial_state": initial, "summary": summary}

    def prepare(
        self, request: OrbitSimulationRequest, cancelled: Event | None = None
    ) -> tuple[dict[str, Any], PreparedEnvironment]:
        clock = OrbitClock(request.initial_state.epoch)
        duration = clock.validate_window(request.end)
        eop = request.eop.provider()
        eop.at(clock.epoch - timedelta(seconds=0.5))
        eop.at(request.end + timedelta(seconds=0.5))
        spacecraft = SpacecraftProvider(request.spacecraft, clock.epoch, request.end)
        environment = (
            self.models.prepare_orbit_evaluator(
                request.environment, (clock.epoch, request.end), cancelled
            )
            if request.forces.drag
            else ConstantEnvironment(0, "drag disabled")
        )
        converted = self.convert({"initial_state": request.initial_state, "eop": request.eop})
        height = converted["geodetic"][2]
        if (
            not environment.altitude_range_m[0]
            <= request.stop_altitude_km * 1000
            < environment.altitude_range_m[1]
        ):
            raise ValueError("stop_altitude_km: must lie inside model altitude domain")
        if not request.stop_altitude_km * 1000 < height <= environment.altitude_range_m[1]:
            raise ValueError("initial_state.altitude: already at/beyond a stop boundary")
        warnings = ["假想卫星科研模拟；数值容差不代表真实星历精度"]
        environment_warnings = environment.provenance.get("warnings", ())
        if isinstance(environment_warnings, (tuple, list)):
            warnings.extend(str(warning) for warning in environment_warnings)
        if eop.mode == "simplified_zero":
            warnings.append("显式简化 EOP：UT1−UTC、极移取零；未验证实际位置误差")
        if eop.predicted:
            warnings.append("EOP 包含预报值")
        if request.environment.kind == "model" and request.forces.drag:
            warnings.append("当前未完成沿轨原生双模型 V06 验收")
            warnings.append(
                "Manual 值须已按模型时标准备，不补缺或外推"
                if request.environment.driver_mode == "manual"
                else f"{request.environment.driver_mode} 对应时段驱动已冻结；缺测拒绝，无静默补值"
            )
        warnings.append("风场未接入 HWM；共转开启时为地球自转大气、地固系风速为零")
        if request.integration.max_step_s > 60:
            warnings.append(
                "最大积分步长大于推荐起点 60 s；求解器会自适应缩步，请用步长减半核对收敛"
            )
        if request.output_step_s > converted["period_s"] / 30:
            warnings.append("输出间隔每圈少于 30 点，轨迹连线和分析曲线可能混叠；低轨建议 30–60 s")
        if spacecraft.parameters_at(clock.epoch).cd_area_over_mass_m2_kg == 0:
            warnings.append("零气动响应 Cd A/m=0")
        if converted["perigee_reference_height_m"] < request.stop_altitude_km * 1000:
            warnings.append("初始密切轨道近地点参考球面高度低于停止阈值；传播将按实际椭球高停止")
        for name, field in spacecraft.fields.items():
            if field.mode == "series":
                gaps = [
                    (b[0] - a[0]).total_seconds()
                    for a, b in zip(field.samples, field.samples[1:], strict=False)
                ]
                if max(gaps) > 86400:
                    warnings.append(
                        f"{name} 最大序列间隔 {max(gaps):g} s；按用户选择的插值策略使用"
                    )
        boundaries = {
            clock.seconds(t)
            for t in (
                *spacecraft.breakpoints(clock.epoch, request.end),
                *environment.breakpoints(clock.epoch, request.end),
            )
        }
        estimated = len(
            set(np.arange(0, duration, request.output_step_s).tolist()) | boundaries | {duration}
        )
        if estimated > 300001:
            raise ValueError("output: input boundaries exceed the 300001-point budget")
        return {
            "allowed": True,
            "end_utc": request.end.isoformat(),
            "duration_s": duration,
            "estimated_output_points": estimated,
            "estimated_bytes": estimated * 1500,
            "coverage": {
                "required_start": clock.epoch.isoformat(),
                "required_end": request.end.isoformat(),
                "environment_start": request.environment.valid_start.isoformat(),
                "environment_end": request.environment.valid_end.isoformat(),
                "eop_derivative_padding_s": 0.5,
            },
            "initial": converted,
            "warnings": warnings,
        }, environment

    def preflight(self, payload: dict[str, Any], cancelled: Event | None = None) -> dict[str, Any]:
        request = OrbitSimulationRequest.model_validate(payload)
        return self.prepare(request, cancelled)[0]

    def preview(self, payload: dict[str, Any], cancelled: Event) -> dict[str, Any]:
        request = OrbitSimulationRequest.model_validate(payload)
        initial = self.convert({"initial_state": request.initial_state, "eop": request.eop})
        seconds = initial["period_s"]
        preview = request.model_copy(
            update={
                "end": OrbitClock(request.initial_state.epoch).at(seconds),
                "forces": request.forces.model_copy(update={"drag": False, "j2": False}),
                "output_step_s": seconds / 180,
                "stop_altitude_km": 0.0,
            }
        )
        points: list[dict[str, Any]] = []
        result = OrbitPropagator().propagate(
            preview,
            ConstantEnvironment(0, "synthetic two-body preview"),
            cancelled,
            lambda _: None,
            lambda batch: points.extend(batch),
        )
        return {
            "preview": True,
            "assumptions": "一圈理想二体预览，关闭 J2 和阻力；不写入历史",
            "status": result.status,
            "columns": {key: [p[key] for p in points] for key in points[0]},
        }

    def run(
        self, payload: dict[str, Any], cancelled: Event, report: Callable[[object], None]
    ) -> dict[str, Any]:
        if not payload.get("name") or not str(payload["name"]).strip():
            payload = {**payload, "name": self.store.repository.next_name()}
        request = OrbitSimulationRequest.model_validate(payload)
        report("轨道预检与冻结输入")
        preflight, environment = self.prepare(request, cancelled)
        if request.forces.drag and request.environment.kind == "model":
            request = request.model_copy(
                update={
                    "environment": EnvironmentConfig.model_validate(
                        environment.provenance["environment_snapshot"]
                    )
                }
            )
        run_id = str(uuid4())
        root = self.store.root
        root.mkdir(parents=True, exist_ok=True)
        staging = root / f".{run_id}.partial"
        staging.mkdir()
        write_json(staging / "request.json", request.model_dump(mode="json"))
        write_json(staging / "spacecraft_snapshot.json", request.spacecraft.model_dump(mode="json"))
        write_json(staging / "environment_snapshot.json", environment.provenance)
        write_json(staging / "eop_snapshot.json", request.eop.model_dump(mode="json"))
        writer = OrbitWriter(staging / "trajectory.nc", request.initial_state.epoch.isoformat())
        try:
            result = OrbitPropagator().propagate(
                request, environment, cancelled, report, writer.append
            )
        finally:
            writer.close()
        write_json(staging / "diagnostics.json", result.diagnostics)
        model_name = "未计算密度"
        if request.forces.drag:
            model_name = (
                self.models.registry.get(request.environment.model).get_metadata().model_name
                if request.environment.model
                else "恒定密度"
            )
        manifest = {
            "schema_version": 1,
            "run_id": run_id,
            "name": request.name,
            "parent_run_id": request.parent_run_id,
            "status": result.status,
            "partial": result.status != "completed",
            "termination_reason": result.termination_reason,
            "created_at": datetime.now(UTC).isoformat(),
            "epoch": request.initial_state.epoch.isoformat(),
            "actual_end": result.actual_end.isoformat(),
            "sample_count": writer.count,
            "scenario": request.environment.scenario,
            "model": request.environment.model or "synthetic constant",
            "model_name": model_name,
            "warnings": preflight["warnings"],
            "diagnostics": result.diagnostics,
            "constants": {"mu_m3_s2": MU, "earth_radius_m": EARTH_RADIUS_M, "j2": J2},
            "versions": {
                name: version(name) for name in ("thermodensity-studio", "numpy", "scipy", "pyerfa")
            },
            "code_revision": _git_commit(),
            "code_sha256": code_fingerprint(),
            "time_data": {
                "leap_seconds": erfa.leap_seconds.get().tolist(),
                "eop": request.eop.model_dump(mode="json"),
            },
            "assumptions": [
                "no wind",
                "time-variable mass changes drag only; no thrust",
                "WGS84 ellipsoid",
            ],
            "sha256": {path.name: sha256(path) for path in staging.iterdir() if path.is_file()},
        }
        manifest["storage_name"] = storage_name(manifest)
        write_json(staging / "manifest.json", manifest)
        staging.rename(root / f"{manifest['storage_name']}__{run_id}")
        self.store.repository.record(manifest)
        report(f"轨道 {result.status} · {writer.count} 点 · {result.termination_reason}")
        return {"run_id": run_id, "manifest": manifest}

    def rerun_payload(self, run_id: str) -> dict[str, Any]:
        manifest = self.store.manifest(run_id)
        if manifest["code_revision"] != _git_commit() or manifest["versions"]["scipy"] != version(
            "scipy"
        ):
            raise ValueError(
                "frozen rerun: software version differs; copy request as a new scenario instead"
            )
        payload = self.request_snapshot(run_id)
        payload["parent_run_id"] = run_id
        payload["name"] += " · 冻结重跑"
        return dict(payload)

    def history(self, limit: int = 100, offset: int = 0) -> dict[str, Any]:
        return {
            "next_name": self.store.repository.next_name(),
            "runs": [
                {
                    key: row.get(key)
                    for key in (
                        "run_id",
                        "name",
                        "status",
                        "actual_end",
                        "epoch",
                        "model",
                        "partial",
                        "storage_name",
                        "model_name",
                    )
                }
                for row in self.store.repository.list_runs(limit, offset)
            ],
            "warnings": self.recovery_warnings,
        }

    def results(self, run_id: str, **query: Any) -> dict[str, Any]:
        return self.store.read(run_id, **query)

    def averages(self, run_id: str, cancelled: Event) -> dict[str, Any]:
        from thermodensity.services.orbit_analysis import orbit_averages

        return orbit_averages(self.store, run_id, cancelled)

    def context(self, run_id: str, cancelled: Event, *, download: bool = False) -> dict[str, Any]:
        from thermodensity.orbit.time_system import utc

        manifest = self.store.manifest(run_id)
        data = DataService(ObservationRepository(self.models.history.database_path))
        result = observation_context(
            data,
            utc(manifest["epoch"]),
            utc(manifest["actual_end"]),
            cancelled,
            budget=None if download else 3000,
        )
        return {"run_id": run_id, "download": download, **result}

    def sample_at(self, run_id: str, seconds: float) -> dict[str, Any]:
        self.store.manifest(run_id)
        with h5netcdf.File(self.store.directory(run_id) / "trajectory.nc", "r") as file:
            count = int(file.attrs["valid_count"])
            times = np.asarray(file.variables["elapsed_s"][:count])
            if not len(times) or not np.isfinite(seconds) or not times[0] <= seconds <= times[-1]:
                raise ValueError("orbit sample: requested time outside accepted trajectory")
            index = int(np.argmin(np.abs(times - seconds)))
        data = self.results(run_id, offset=index, limit=1)
        return {
            "index": index,
            "time_error_s": float(times[index] - seconds),
            "columns": data["columns"],
            "interpolation": "none; nearest original output sample",
        }

    def normalize(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = OrbitSimulationRequest.model_validate(payload)
        SpacecraftProvider(request.spacecraft, request.initial_state.epoch, request.end)
        self.convert({"initial_state": request.initial_state, "eop": request.eop})
        if request.environment.model:
            self.models.registry.get(request.environment.model)
        return request.model_dump(mode="json")

    def request_snapshot(self, run_id: str) -> dict[str, Any]:
        manifest = self.store.manifest(run_id)
        payload = dict(
            json.loads((self.store.directory(run_id) / "request.json").read_text("utf-8"))
        )
        payload["name"] = manifest["name"]
        return payload

    def rename(self, run_id: str, name: str) -> dict[str, Any]:
        return {"run_id": run_id, "manifest": self.store.rename(run_id, name)}

    def export(self, run_id: str, cancelled: Event) -> dict[str, Any]:
        from thermodensity.export.orbit_export import export_orbit

        return export_orbit(self.store, self.data_root / "exports" / "orbits", run_id, cancelled)

    def download(self, run_id: str, export_id: str) -> Path:
        self.store.directory(run_id)
        from uuid import UUID

        if str(UUID(export_id)) != export_id:
            raise ValueError("orbit export: invalid ID")
        root = (self.data_root / "exports" / "orbits").resolve()
        directory = root / run_id
        candidates = list(directory.glob(f"*__{export_id}.zip"))
        path = candidates[0] if len(candidates) == 1 else directory / f"{export_id}.zip"
        if not path.is_file() or path.resolve().parent.parent != root or path.is_symlink():
            raise ValueError("orbit export: unavailable file")
        return path

    def compare(
        self, payload: dict[str, Any], cancelled: Event, report: Callable[[object], None]
    ) -> dict[str, Any]:
        a_id, b_id = str(payload["a"]), str(payload["b"])
        if payload.get("mode") == "same_trajectory":
            return self.compare_density(a_id, b_id, cancelled, report)
        a_manifest, b_manifest = self.store.manifest(a_id), self.store.manifest(b_id)
        keys = [
            "time_utc",
            "elapsed_s",
            "position_gcrs_m",
            "velocity_gcrs_m_s",
            "density_kg_m3",
            "semimajor_axis_m",
        ]
        data = []
        for run_id in (a_id, b_id):
            if cancelled.is_set():
                from thermodensity.core.exceptions import SimulationCancelled

                raise SimulationCancelled("orbit comparison cancelled")
            with h5netcdf.File(self.store.directory(run_id) / "trajectory.nc", "r") as file:
                count = int(file.attrs["valid_count"])
                columns = {key: np.asarray(file.variables[key][:count]) for key in keys}
                columns["time_utc"] = np.asarray(
                    [
                        value.decode() if isinstance(value, bytes) else value
                        for value in columns["time_utc"]
                    ]
                )
                data.append(columns)
        difference = compare_trajectories(*data)
        count = len(difference["elapsed_s"])
        indices = np.unique(np.linspace(0, count - 1, min(count, 2000), dtype=int))
        maximum = float(np.max(difference["rtn_and_distance_m"][:, 3]))
        a_config, b_config = self.request_snapshot(a_id), self.request_snapshot(b_id)
        controls = [
            key
            for key in (
                "initial_state",
                "spacecraft",
                "forces",
                "integration",
                "eop",
                "environment",
            )
            if a_config[key] != b_config[key]
        ]
        report(f"比较完成 · {count} 个共同 UTC · 最大距离 {maximum:g} m")
        return {
            "a": a_id,
            "b": b_id,
            "direction": "A − B; RTN defined by B GCRS state",
            "shared_samples": count,
            "maximum_distance_m": maximum,
            "different_controls": controls,
            "partial_inputs": [a_manifest["partial"], b_manifest["partial"]],
            "columns": {key: values[indices] for key, values in difference.items()},
            "warning": "独立耦合传播的位置分离会改变密度取样位置；模型差异不是相对真实轨道的误差",
        }

    def compare_density(
        self, a_id: str, b_id: str, cancelled: Event, report: Callable[[object], None]
    ) -> dict[str, Any]:
        from thermodensity.core.exceptions import SimulationCancelled
        from thermodensity.orbit.time_system import utc

        self.store.manifest(a_id)
        reference = self.store.manifest(b_id)
        config = OrbitSimulationRequest.model_validate(self.request_snapshot(a_id))
        if (
            not config.environment.valid_start
            <= utc(reference["epoch"])
            <= utc(reference["actual_end"])
            <= config.environment.valid_end
        ):
            raise ValueError(
                "same trajectory: candidate environment does not cover reference UTC window"
            )
        environment = self.models.prepare_orbit_evaluator(
            config.environment, (utc(reference["epoch"]), utc(reference["actual_end"]))
        )
        rows = []
        with h5netcdf.File(self.store.directory(b_id) / "trajectory.nc", "r") as file:
            count = int(file.attrs["valid_count"])
            keys = (
                "time_utc",
                "latitude_deg",
                "longitude_deg",
                "altitude_m",
                "density_kg_m3",
                "elapsed_s",
            )
            for offset in range(0, count, 512):
                if cancelled.is_set():
                    raise SimulationCancelled("same-trajectory comparison cancelled")
                block = {
                    key: file.variables[key][offset : min(count, offset + 512)] for key in keys
                }
                for index, stamp in enumerate(block["time_utc"]):
                    stamp = stamp.decode() if isinstance(stamp, bytes) else str(stamp)
                    altitude = float(block["altitude_m"][index])
                    if (
                        not environment.altitude_range_m[0]
                        <= altitude
                        <= environment.altitude_range_m[1]
                    ):
                        raise ValueError(
                            f"same trajectory: candidate model domain exceeded at {stamp}"
                        )
                    air = environment.sample(
                        utc(stamp),
                        float(block["latitude_deg"][index]),
                        float(block["longitude_deg"][index]),
                        altitude,
                    )
                    b = float(block["density_kg_m3"][index])
                    rows.append(
                        [
                            float(block["elapsed_s"][index]),
                            air.density_kg_m3 - b,
                            air.density_kg_m3 / b if b > 0 else np.nan,
                        ]
                    )
                report(f"同轨密度比较 · {min(count, offset + 512)}/{count}")
        values = np.asarray(rows)
        indices = np.unique(np.linspace(0, len(rows) - 1, min(len(rows), 2000), dtype=int))
        valid = values[np.isfinite(values[:, 1]), 1]
        return {
            "a": a_id,
            "b": b_id,
            "direction": "A density − B density, on B trajectory",
            "mode": "same_trajectory",
            "shared_samples": len(rows),
            "mean_density_difference_kg_m3": float(np.mean(valid)) if valid.size else None,
            "maximum_density_difference_kg_m3": float(np.max(np.abs(valid)))
            if valid.size
            else None,
            "columns": {
                "elapsed_s": values[indices, 0],
                "density_difference_kg_m3": values[indices, 1],
                "density_ratio": values[indices, 2],
            },
            "warning": "所有候选密度均在参考 B 的相同 UTC、经纬度和高度求值，不反馈轨道",
        }
