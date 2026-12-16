"""Orbit application boundary: preflight, immutable runs, history and result queries."""

import json
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from threading import Event
from time import perf_counter
from typing import Any
from uuid import uuid4

import erfa
import h5netcdf
import numpy as np

from thermodensity.core.files import file_sha256
from thermodensity.core.workspace_lock import workspace_lock
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.repositories.orbit_runs import OrbitRunRepository
from thermodensity.orbit.atmosphere import ConstantEnvironment, PreparedEnvironment
from thermodensity.orbit.calibration import Residuals
from thermodensity.orbit.constants import EARTH_RADIUS_M, J2, MU
from thermodensity.orbit.elements import period, state_to_elements
from thermodensity.orbit.frames import geodetic, to_itrs
from thermodensity.orbit.naming import storage_name
from thermodensity.orbit.observed_density import DensitySeries, ReferenceAtmosphere
from thermodensity.orbit.presets import PRESETS, height_elements, preset
from thermodensity.orbit.propagation import OrbitPropagator, output_schedule
from thermodensity.orbit.schemas import (
    EnvironmentConfig,
    EopConfig,
    InitialState,
    OrbitSimulationRequest,
)
from thermodensity.orbit.spacecraft import SpacecraftProvider
from thermodensity.orbit.state import initial_gcrs
from thermodensity.orbit.time_system import OrbitClock, utc
from thermodensity.services.data_service import DataService
from thermodensity.services.model_service import ModelService, _git_commit
from thermodensity.services.orbit_assets import OrbitAssets
from thermodensity.services.orbit_comparison import ComparisonTrackWindows, evolution_comparison
from thermodensity.services.orbit_context import observation_context
from thermodensity.services.orbit_environment_service import validate_forecast
from thermodensity.services.orbit_store import OrbitStore, OrbitWriter, point_losses, write_json


def code_fingerprint() -> str:
    """Content hash includes uncommitted source changes, independent of a Git label."""
    root = Path(__file__).parents[1]
    digest = sha256()
    for path in sorted(root.rglob("*.py")):
        digest.update(str(path.relative_to(root)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _runtime_versions() -> dict[str, str]:
    return {name: version(name) for name in ("thermodensity-studio", "numpy", "scipy", "pyerfa")}


def _leap_seconds() -> list[list[float]]:
    # Compare the same JSON shape used by saved manifests, including leap table updates.
    return [list(entry) for entry in erfa.leap_seconds.get().tolist()]


class OrbitService:
    def __init__(self, models: ModelService, data_root: Path) -> None:
        self.assets = OrbitAssets(data_root)
        self.models = models
        self.data_root = data_root
        self.store = OrbitStore(
            data_root / "orbits", OrbitRunRepository(models.history.database_path)
        )
        self.recovery_warnings = self.store.recover()
        self.comparison_windows = ComparisonTrackWindows(self.store)

    def options(self) -> dict[str, Any]:
        return {
            "next_name": self.store.repository.next_name(),
            "calibrations": self.assets.fits(),
            "egm96_sha256": self.assets.available_gravity(),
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
                    "supported_driver_modes": sorted(m.supported_driver_modes),
                    "model_options": {
                        k: v for k, v in m.model_options.items() if k != "batch_rows"
                    },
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
        default = "tmd_minute_linear" if metadata.model_id == "tmd_resnet" else "step"
        return {
            "drivers": import_environment_csv(
                content,
                metadata,
                str(payload.get("interpolation", default)),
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

    def import_orbit_data(self, payload: dict[str, Any], cancelled: Event) -> dict[str, Any]:
        return self.assets.ingest(payload, cancelled)

    def environment(
        self,
        config: EnvironmentConfig,
        start: datetime,
        end: datetime,
        eop: EopConfig,
        cancelled: Event | None,
    ) -> PreparedEnvironment:
        token = cancelled or Event()
        if config.series:
            return self.assets.density(config.series, start, end, token)
        inner = self.models.prepare_orbit_evaluator(config, (start, end), cancelled)
        if config.sample_reference:
            reference = self.assets.reference(config.sample_reference, token)
            reference.coverage(start, end)
            return ReferenceAtmosphere(inner, reference, eop.provider())
        return inner

    def calibration(self, request: OrbitSimulationRequest) -> dict[str, Any]:
        link = request.spacecraft.calibration
        if not link:
            raise ValueError("未选择标定结果")
        record = dict(json.loads(self.assets.read(link.sha256)))
        params = request.spacecraft.model_copy(update={"calibration": None})
        original = record["configuration"]["spacecraft"]
        if record["fit"]["scale"] != link.scale or original != params.model_dump(mode="json"):
            raise ValueError("卫星参数或倍率与原标定不符，请重新标定")
        sat = record["reference"]["satellite"]
        sources = (
            request.environment.series,
            request.environment.sample_reference,
            request.assessment.reference if request.assessment else None,
        )
        if any(src and src.satellite != sat for src in sources):
            raise ValueError("卫星编号与标定记录不一致")
        if request.environment.scenario == "forecast":
            raise ValueError("当前等效标定仅用于回算或假设验证")
        if request.assessment and utc(record["fit"]["end"]) > request.initial_state.epoch:
            raise ValueError("检验时段与原标定时段重叠，请调整起点")
        return record

    def validate_science(
        self, payload: dict[str, Any], cancelled: Event, report: Callable[[object], None]
    ) -> dict[str, Any]:
        from thermodensity.services.orbit_validation_service import run_validation

        with self.assets.batch():
            return run_validation(self, payload, cancelled, report)

    def prepare(
        self, request: OrbitSimulationRequest, cancelled: Event | None = None
    ) -> tuple[dict[str, Any], PreparedEnvironment]:
        clock = OrbitClock(request.initial_state.epoch)
        duration = clock.validate_window(request.end)
        if request.assessment:
            request.environment.check_satellite(request.assessment.reference)
        validate_forecast(request.environment, (clock.epoch, request.end))
        eop = request.eop.provider()
        eop.check_stencil(clock.epoch, request.end)
        spacecraft = SpacecraftProvider(request.spacecraft, clock.epoch, request.end)
        environment = (
            self.environment(request.environment, clock.epoch, request.end, request.eop, cancelled)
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
        field = self.assets.field(request.forces)
        warnings = ["假想卫星科研模拟；数值容差不代表真实星历精度"]
        if request.assessment or request.environment.series:
            warnings[0] = "科研回算，数据用途与来源由用户声明，数值容差不代表真实星历精度"
        if field:
            warnings.append(
                f"实验性 EGM96 {field.degree}×{field.degree}，静态场，密切根数以 WGS84 μ 定义"
            )
        if request.spacecraft.calibration:
            record = self.calibration(request)
            warnings.append(
                f"沿用等效 K 倍率 {request.spacecraft.calibration.scale:.7g}，不能据此识别真实 Cd"
            )
            if record["configuration"]["forces"] != request.forces.model_dump(mode="json"):
                warnings.append("本次力模型与原标定条件不同")
            if record["configuration"]["environment"] != request.environment.model_dump(
                mode="json"
            ):
                warnings.append("本次密度条件与原标定不同，沿用同一倍率供对照")
        if request.assessment:
            if request.environment.scenario == "forecast":
                raise ValueError("参考验证只接受历史或合成输入")
            ref = self.assets.reference(request.assessment.reference, cancelled or Event())
            ref.coverage(clock.epoch, request.end)
            warnings.append("位置残差基于参考状态取样，含初值、摄动与观测误差。")
        if request.environment.sample_reference:
            warnings.append("沿参考轨道取样，位置偏离后仍使用原路径。")
        environment_warnings = environment.provenance.get("warnings", ())
        if isinstance(environment_warnings, (tuple, list)):
            warnings.extend(str(warning) for warning in environment_warnings)
        if eop.mode == "simplified_zero":
            warnings.append("显式简化 EOP：UT1−UTC、极移取零；未验证实际位置误差")
        if eop.predicted:
            warnings.append("EOP 包含预报值")
        if request.environment.scenario == "forecast":
            warnings.append("外部预报来源与签发时间由用户声明，未独立核验签发时的驱动可得性")
        if request.environment.kind == "model" and request.forces.drag:
            warnings.append("当前未完成沿轨原生双模型 V06 验收")
            warnings.append(
                "Manual 值须已按模型时标准备，不补缺或外推"
                if request.environment.driver_mode == "manual"
                else "TMD 对应时段驱动已冻结，分钟缺测按独立的缺测策略处理，缺少必要端点时停止"
                if request.environment.model == "tmd_resnet"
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
        _, targets = output_schedule(request, spacecraft, environment)
        estimated = len(targets)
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
        with self.assets.batch():
            result, env = self.prepare(request, cancelled)
            field = self.assets.field(request.forces)
            if field:
                # A local benchmark for the gravity term only. DOP853 uses
                # 12 stages plus 3 for dense output on each accepted step.
                xyz = result["initial"]["itrs_si"][:3]
                step = request.integration.max_step_s
                if isinstance(env, DensitySeries):
                    step = min(step, env.step)
                begin = perf_counter()
                for _ in range(32):
                    field.acceleration(xyz)
                per_call = (perf_counter() - begin) / 32
                calls = (
                    15 * int(np.ceil(result["duration_s"] / step))
                    + result["estimated_output_points"]
                )
                result["gravity_estimate_s"] = calls * per_call
                result["warnings"].append(
                    f"本机单次传播的球谐求值粗估 {result['gravity_estimate_s']:.2f} 秒，"
                    "按步长上限估算，未计缩步、标定迭代、环境求值及文件读写"
                )
            return result

    def preview(self, payload: dict[str, Any], cancelled: Event) -> dict[str, Any]:
        request = OrbitSimulationRequest.model_validate(payload)
        initial = self.convert({"initial_state": request.initial_state, "eop": request.eop})
        seconds = initial["period_s"]
        preview = request.model_copy(
            update={
                "end": OrbitClock(request.initial_state.epoch).at(seconds),
                "forces": request.forces.model_copy(
                    update={"drag": False, "j2": False, "egm96": None}
                ),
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
        columns = {key: [p[key] for p in points] for key in points[0]}
        columns.update(point_losses(columns, points[0]["altitude_m"]))
        return {
            "preview": True,
            "assumptions": "一圈理想二体预览，关闭 J2 和阻力；不写入历史",
            "status": result.status,
            "columns": columns,
        }

    def run(
        self,
        payload: dict[str, Any],
        cancelled: Event,
        report: Callable[[object], None],
        *,
        frozen_run_id: str | None = None,
    ) -> dict[str, Any]:
        created_at = self.store.repository.local_now()
        if not payload.get("name") or not str(payload["name"]).strip():
            payload = {**payload, "name": self.store.repository.next_name(created_at)}
        request = OrbitSimulationRequest.model_validate(payload)
        if frozen_run_id is not None:
            # Python callers may reuse or modify a previously issued payload.
            expected = OrbitSimulationRequest.model_validate(self.rerun_payload(frozen_run_id))
            if request != expected:
                raise ValueError("frozen rerun: inputs changed; copy as a new scenario")
        report("轨道预检与冻结输入")
        preflight, environment = self.prepare(request, cancelled)
        if frozen_run_id is not None:
            path = self.store.directory(frozen_run_id) / "environment_snapshot.json"
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved.get("sampling") != environment.provenance.get("sampling"):
                raise ValueError(
                    "frozen rerun: sampling or backend differs; copy as a new scenario"
                )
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
        if request.spacecraft.calibration:
            write_json(staging / "calibration.json", self.calibration(request))
        score = (
            Residuals(self.assets.reference(request.assessment.reference, cancelled), request)
            if request.assessment
            else None
        )
        writer = OrbitWriter(staging / "trajectory.nc", request.initial_state.epoch.isoformat())
        try:
            field = self.assets.field(request.forces)

            def append(batch: list[dict[str, Any]]) -> None:
                if score:
                    score.add(batch)
                writer.append(batch)

            result = OrbitPropagator(field).propagate(
                request, environment, cancelled, report, append
            )
        finally:
            writer.close()
        if score:
            result.diagnostics["assessment"] = score.summary()
        write_json(staging / "diagnostics.json", result.diagnostics)
        if not request.forces.drag:
            model_name = "未计算密度"
        elif request.environment.model:
            model_name = (
                self.models.registry.get(request.environment.model).get_metadata().model_name
            )
        elif request.environment.series:
            observed = request.environment.series.purpose == "observation"
            model_name = "实测反演密度" if observed else "对照密度序列"
        else:
            model_name = "恒定密度"
        manifest = {
            "schema_version": 1,
            "run_id": run_id,
            "name": request.name,
            "parent_run_id": request.parent_run_id,
            "status": result.status,
            "partial": result.status != "completed",
            "termination_reason": result.termination_reason,
            "created_at": created_at.astimezone(UTC).isoformat(),
            "epoch": request.initial_state.epoch.isoformat(),
            "actual_end": result.actual_end.isoformat(),
            "sample_count": writer.count,
            "scenario": request.environment.scenario,
            "model": request.environment.model
            or ("density_series" if request.environment.series else "synthetic constant"),
            "model_name": model_name,
            "warnings": preflight["warnings"],
            "diagnostics": result.diagnostics,
            "constants": {
                "mu_m3_s2": MU,
                "earth_radius_m": EARTH_RADIUS_M,
                "j2": J2,
                **(
                    {
                        "gravity_field": {
                            "name": "EGM96",
                            "degree": field.degree,
                            "order": field.degree,
                            "mu_m3_s2": field.mu,
                            "radius_m": field.radius,
                            "tide_system": "tide_free",
                            "normalization": "fully_normalized",
                            "sha256": request.forces.egm96.sha256,
                            "gravity_m_s2": "total static gravity in GCRS",
                            "element_reference": "WGS84",
                        }
                    }
                    if field and request.forces.egm96
                    else {}
                ),
            },
            "versions": _runtime_versions(),
            "code_revision": _git_commit(),
            "code_sha256": code_fingerprint(),
            "time_data": {
                "leap_seconds": _leap_seconds(),
                "eop": request.eop.model_dump(mode="json"),
            },
            "assumptions": [
                "no wind",
                "time-variable mass changes drag only; no thrust",
                "WGS84 ellipsoid",
            ],
            "sha256": {
                path.name: file_sha256(path) for path in staging.iterdir() if path.is_file()
            },
        }
        manifest["storage_name"] = storage_name(manifest)
        write_json(staging / "manifest.json", manifest)
        # Publish the directory and its index together with respect to workspace backups.
        with workspace_lock(self.data_root):
            staging.rename(root / f"{manifest['storage_name']}__{run_id}")
            self.store.repository.record(manifest)
        report(f"轨道 {result.status} · {writer.count} 点 · {result.termination_reason}")
        return {"run_id": run_id, "manifest": manifest}

    def rerun_payload(self, run_id: str) -> dict[str, Any]:
        manifest = self.store.manifest(run_id)
        time_data = manifest.get("time_data")
        if (
            not {
                "request.json",
                "environment_snapshot.json",
                "spacecraft_snapshot.json",
                "eop_snapshot.json",
                "trajectory.nc",
            }
            <= manifest["sha256"].keys()
            or not manifest.get("code_revision")
            or manifest["code_revision"] != _git_commit()
            or manifest.get("code_sha256") != code_fingerprint()
            or manifest.get("versions") != _runtime_versions()
            or not isinstance(time_data, dict)
            or time_data.get("leap_seconds") != _leap_seconds()
        ):
            raise ValueError(
                "frozen rerun: 代码指纹、修订、依赖版本或闰秒表不一致或缺失，请复制为新情景"
            )
        payload = self._read_request(run_id, manifest["name"])
        request = OrbitSimulationRequest.model_validate(payload)
        config = request.environment
        validate_forecast(config, (request.initial_state.epoch, request.end))
        if request.forces.drag and config.kind == "model":
            assert config.model is not None
            meta = self.models.registry.get(config.model).get_metadata()
            saved = json.loads(
                (self.store.directory(run_id) / "environment_snapshot.json").read_text("utf-8")
            )
            identity = saved.get("metadata")
            keys = ("model_id", "model_version", "package_name", "package_version")
            options = dict(meta.orbit_model_options) | dict(config.model_options)
            if (
                not isinstance(identity, dict)
                or any(key not in identity or identity[key] != getattr(meta, key) for key in keys)
                or saved.get("effective_model_options") != options
            ):
                raise ValueError("frozen rerun: 模型、后端版本或选项已变化，请复制为新情景")
        payload["parent_run_id"] = run_id
        suffix = " · 冻结重跑"
        payload["name"] = payload["name"][: 200 - len(suffix)] + suffix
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

    def comparison_window(self, window_id: str, display_index: int) -> dict[str, Any]:
        return self.comparison_windows.read(window_id, display_index)

    def track_points(
        self, *, run_id: str | None, window_id: str | None, offset: int
    ) -> dict[str, Any]:
        if run_id and window_id is None:
            return self.store.track_points(run_id, offset)
        if window_id and run_id is None:
            return self.comparison_windows.track_points(window_id, offset)
        raise ValueError("请指定单条轨道记录或一个比较窗口")

    def averages(self, run_id: str, cancelled: Event, *, recompute: bool = False) -> dict[str, Any]:
        from thermodensity.services.orbit_analysis import orbit_averages

        return orbit_averages(self.store, run_id, cancelled, recompute=recompute)

    def context(self, run_id: str, cancelled: Event, *, download: bool = False) -> dict[str, Any]:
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
        return self._read_request(run_id, self.store.manifest(run_id)["name"])

    def _read_request(self, run_id: str, name: str) -> dict[str, Any]:
        payload = dict(
            json.loads((self.store.directory(run_id) / "request.json").read_text("utf-8"))
        )
        payload["name"] = name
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
        if payload.get("mode", "evolution") not in {"evolution", "coupled"}:
            raise ValueError("unknown orbit comparison mode")
        result = evolution_comparison(
            self.store,
            a_id,
            b_id,
            self.request_snapshot(a_id),
            self.request_snapshot(b_id),
            cancelled,
            payload.get("reference"),
            lambda columns, selected: self.comparison_windows.save((a_id, b_id), columns, selected),
        )
        report(f"轨道演化比较完成 · {result['shared_samples']} 个共同 UTC")
        return result

    def compare_density(
        self, a_id: str, b_id: str, cancelled: Event, report: Callable[[object], None]
    ) -> dict[str, Any]:
        from thermodensity.core.exceptions import SimulationCancelled

        candidate = self.store.manifest(a_id)
        reference = self.store.manifest(b_id)
        config = OrbitSimulationRequest.model_validate(self._read_request(a_id, candidate["name"]))
        baseline = OrbitSimulationRequest.model_validate(
            self._read_request(b_id, reference["name"])
        )
        if not baseline.forces.drag:
            raise ValueError("参考 B 关闭阻力，未计算密度，无法做同轨比较")
        if (
            config.environment.series
            or baseline.environment.series
            or baseline.environment.sample_reference
        ):
            raise ValueError("原路径回放密度无法视为 B 轨迹上的求值，请使用轨道演化比较")
        if (
            not config.environment.valid_start
            <= utc(reference["epoch"])
            <= utc(reference["actual_end"])
            <= config.environment.valid_end
        ):
            raise ValueError(
                "same trajectory: candidate environment does not cover reference UTC window"
            )
        # Same-trajectory mode reuses A's frozen drivers, never its geometry.
        warning = "所有候选密度均在参考 B 的相同 UTC、经纬度和高度求值，不反馈轨道"
        environment_config = config.environment
        if environment_config.sample_reference:
            environment_config = environment_config.model_copy(update={"sample_reference": None})
            warning += "；A 原按参考轨道取样，本次改在 B 的轨迹上求值"
        environment = self.models.prepare_orbit_evaluator(
            environment_config, (utc(reference["epoch"]), utc(reference["actual_end"])), cancelled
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
            "warning": warning,
        }
