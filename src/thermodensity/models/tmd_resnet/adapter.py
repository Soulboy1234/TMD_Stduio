"""Experimental database/manual adapter for the author's supplied 2023 weights."""

from collections.abc import Mapping
from functools import partial

import numpy as np

from thermodensity.core.exceptions import ModelError
from thermodensity.core.schemas import (
    DensityField,
    DriverInterpolation,
    DriverMode,
    SimulationRequest,
)
from thermodensity.models.base import (
    DriverRequirement,
    ModelDrivers,
    ModelMetadata,
    ModelStatus,
    ResolvedDrivers,
    ValidationReport,
    validate_altitude,
)
from thermodensity.models.tmd_resnet.batching import ROW_LIMITS, choose_rows
from thermodensity.models.tmd_resnet.features import (
    HISTORY_NAMES,
    encode,
    history_tags,
    solar_tags,
)
from thermodensity.models.tmd_resnet.runtime import (
    MC_SAMPLES,
    WEIGHT_SHA256,
    OrbitPredictor,
    Runtime,
    make_masks,
    summarize,
)
from thermodensity.models.tmd_resnet.screening import check_manual_fill, screening_summaries

VERSION = "SYMH_AE_IMF_noDaily / lr3 / 2023-08-29-19-50"
POLE_POLICY = "exact_pole_lon_0_first_sample_v1"
POLE_WARNING = "正南北极按经度 0° 编码，同一极点复用首组统计量。近极区仍对经度敏感，适用性待验证。"
TMD_DEFAULTS = {"mc_samples": "30", "mc_seed": "0", "current_gap": "linear"}
MC_SEEDS = (0, 1, 42, 2026)
NATIVE_SAMPLING = {
    "weights_sha256": WEIGHT_SHA256,
    "pole_policy": POLE_POLICY,
    "seed_schedule": "mc_seed_plus_global_block_start_v1",
    "std_ddof": 0,
    "sampling_strategy": "native_dropout_point_batches_v2",
    "feature_algorithm": "author_noDaily_67_v1",
}
REQUIREMENTS = (
    DriverRequirement(
        "f107", "sfu", "UTC 当日 F10.7；Database=OMNI 1 AU adjusted", solar_tags, 1e-10, 1000
    ),
    DriverRequirement(
        "f107a", "sfu", "居中81日 F10.7均值；Database=OMNI 1 AU adjusted", solar_tags, 1e-10, 1000
    ),
    *(
        DriverRequirement(
            name,
            unit,
            "当前、0–3、3–6、6–9、9–12、12–33、33–57 h；标签为端点及六组起止",
            partial(history_tags, delayed=name not in {"symh", "ae"}),
            low,
            high,
            width=7,
            tag_count=13,
        )
        for name, unit, low, high in zip(
            HISTORY_NAMES,
            ("nT", "nT", "nT", "nT", "nT", "cm-3", "km/s", "K"),
            (-1000, 1e-10, -1000, -1000, -1000, 1e-10, 0, 1e-10),
            (1000, 10000, 1000, 1000, 1000, 1000, 3000, 1e8),
            strict=True,
        )
    ),
)


def native_replay_options(field: DensityField) -> dict[str, str]:
    """Recover the executed Dropout schedule, including an automatically chosen limit."""
    actual = field.calculation_metadata
    if field.model_version != VERSION or not isinstance(actual, Mapping):
        raise ValueError("TMD 模型版本或采样记录无法核实，请重新计算源结果")
    for key, expected in NATIVE_SAMPLING.items():
        if type(actual.get(key)) is not type(expected) or actual[key] != expected:
            raise ValueError(f"TMD 采样记录 {key} 缺失或不兼容，请重新计算源结果")
    runtime = actual.get("runtime")
    if not isinstance(runtime, str) or not runtime.strip() or runtime == "not loaded":
        raise ValueError("TMD 缺少运行后端记录，无法配对采样")
    chunk = actual.get("chunk_size")
    if type(chunk) is not int or chunk != field.request.chunk_size:
        raise ValueError("TMD 采样块长缺失或与源请求不一致")
    options = {}
    for name, key, choices in (
        ("batch_rows", "max_batch_rows", ROW_LIMITS),
        ("mc_samples", "mc_samples", MC_SAMPLES),
        ("mc_seed", "mc_seed", MC_SEEDS),
    ):
        value = actual.get(key)
        if type(value) is not int or value not in choices:
            raise ValueError(f"TMD 采样记录 {key} 缺失或无效，请重新计算源结果")
        if field.request.model_options.get(name, str(value)) != str(value):
            raise ValueError(f"TMD 采样记录 {key} 与源请求不一致")
        options[name] = str(value)
    return options


class TmdResNet:
    single_valued_poles = True

    def __init__(self, runtime: Runtime | None = None) -> None:
        self.runtime = runtime or Runtime()

    def check_replay_runtime(self, expected: str) -> None:
        """On a cold reopen, verify the backend and actual device before a new run."""
        if self.runtime.version == "not loaded":
            self.runtime.load()
        if self.runtime.version != expected:
            raise ValueError("TMD 运行后端或计算设备已变化，无法按源运行配对采样")

    def get_metadata(self) -> ModelMetadata:
        reason = self.runtime.availability()
        return ModelMetadata(
            model_id="tmd_resnet",
            database_sync_source="omni",
            model_name="TMD_ResNetModel",
            model_version=VERSION,
            package_name="tf-keras",
            source_code="model-local reference/model.py.txt and tool.py.txt",
            reference="Li et al. (2024), https://doi.org/10.1029/2024SW003952",
            valid_altitude_range=(300, 460),
            required_drivers=REQUIREMENTS,
            supported_driver_modes=frozenset({DriverMode.DATABASE, DriverMode.MANUAL}),
            available_outputs=("density", "density_std"),
            license_status="作者已授权本地集成和测试，尚未核实再分发许可。",
            validation_status=reason
            or "experimental: local reference; independent benchmark pending",
            status=ModelStatus.UNAVAILABLE if reason else ModelStatus.EXPERIMENTAL,
            driver_provider="duckdb-omni-tmd-resnet / manual",
            default_driver_mode=DriverMode.DATABASE,
            driver_interpolations=(
                DriverInterpolation.STEP,
                DriverInterpolation.MINUTE_LINEAR,
                DriverInterpolation.LINEAR,
            ),
            default_database_interpolation=DriverInterpolation.LINEAR,
            model_options={
                "current_gap": ("linear", "error"),
                "mc_samples": tuple(map(str, MC_SAMPLES)),
                "batch_rows": tuple(map(str, ROW_LIMITS)),
                "mc_seed": tuple(map(str, MC_SEEDS)),
            },
            orbit_supported=reason is None,
            orbit_disabled_reason=reason or "",
            orbit_driver_cadence_s=60,
            option_modes={"current_gap": ("database",), "driver_interpolation": ("database",)},
            orbit_model_options=TMD_DEFAULTS,
            orbit_warnings=(
                POLE_WARNING,
                "研究试验，仅限椭球高 300–460 km。沿轨固定随机失活掩码，"
                "均值用于阻力，标准差仅表示密度采样离散度。",
                "本地历史库需要 OMNI 分钟数据、太阳通量及其居中 81 日均值。"
                "独立科学基准和多种子轨道收敛待核。",
            ),
        )

    def validate_inputs(
        self, request: SimulationRequest, drivers: ResolvedDrivers
    ) -> ValidationReport:
        report = validate_altitude(request, self.get_metadata())
        errors = list(report.errors)
        if (
            request.driver_mode not in {DriverMode.DATABASE, DriverMode.MANUAL}
            or drivers.mode != request.driver_mode
        ):
            errors.append("TMD requires matching Database or Manual drivers")
        try:
            encode(request, drivers)
        except (KeyError, ValueError, FloatingPointError) as error:
            errors.append(str(error))
        warnings: tuple[str, ...] = (
            POLE_WARNING,
            "研究试验：300–460 km；标准差为 MC Dropout 总体标准差，非观测误差或置信区间",
        )
        if request.model_options.get("mc_samples") == "1":
            warnings += ("单次随机采样，无法评估随机离散程度",)
        if request.driver_mode == DriverMode.MANUAL:
            # Recheck at the adapter boundary, including already resolved inputs.
            assumed = {
                trace.parameter
                for trace in drivers.provenance
                if trace.sources
                and all(
                    s.data_source == "user" and s.product_id == "hypothetical"
                    for s in trace.sources
                )
            }
            for name, values in drivers.values.items():
                try:
                    warning = check_manual_fill(name, values, hypothetical=name in assumed)
                    if warning:
                        warnings += (warning,)
                except ValueError as error:
                    errors.append(str(error))
        if request.driver_mode == DriverMode.DATABASE:
            warnings += ("太阳驱动使用 OMNI 1 AU 调整 F10.7；原训练太阳文本来源仍待独立核验",)
            if request.driver_interpolation != DriverInterpolation.STEP:
                solar = (
                    "两项太阳通量在相邻 UTC 零时之间线性插值"
                    if request.driver_interpolation == DriverInterpolation.LINEAR
                    else "两项太阳通量按 UTC 自然日取值"
                )
                warnings += (
                    f"分钟驱动与各历史均值在相邻整分钟之间线性插值，{solar}。可能用到后续观测。",
                )
        for parameter, stats in screening_summaries(drivers).items():
            affected = stats["interpolated_model_times_utc"]
            if affected:
                warnings += (
                    f"{parameter}：双侧观测线性补缺，当前分钟{stats['current_interpolated_count']}个，"
                    f"空历史窗口{stats['history_interpolated_count']}个。影响模拟 UTC "
                    + "、".join(affected[:3])
                    + (f" 等{len(affected)}个时刻" if len(affected) > 3 else "")
                    + "。补缺误差不包含在Dropout标准差中",
                )
            if stats["unique_excluded_count"]:
                warnings += (
                    f"{parameter}：已从1分钟样本剔除{stats['unique_excluded_count']}个异常点；"
                    f"历史窗口最低原始有效比例{stats['minimum_valid_fraction']:.1%}",
                )
        return ValidationReport(tuple(errors), warnings)

    def resolve_grid_options(self, options: Mapping[str, str], points: int) -> dict[str, str]:
        members = int(options.get("mc_samples", TMD_DEFAULTS["mc_samples"]))
        rows = choose_rows(points, members, options.get("batch_rows"))
        return {**options, "batch_rows": str(rows)}

    def calculate(self, request: SimulationRequest, drivers: ResolvedDrivers) -> DensityField:
        return self.calculate_grid_block(request, drivers, point_offset=0)

    def calculate_grid_block(
        self, request: SimulationRequest, drivers: ResolvedDrivers, *, point_offset: int
    ) -> DensityField:
        """Use the same flattened point indices for whole arrays and streamed grids."""
        report = self.validate_inputs(request, drivers)
        if not report.allowed:
            raise ModelError("; ".join(report.errors))
        members = int(request.model_options.get("mc_samples", TMD_DEFAULTS["mc_samples"]))
        seed = int(request.model_options.get("mc_seed", TMD_DEFAULTS["mc_seed"]))
        if members not in MC_SAMPLES or seed not in MC_SEEDS:
            raise ModelError("Unsupported TMD MC configuration")
        features = encode(request, drivers)
        rows = choose_rows(
            min(len(features), request.chunk_size), members, request.model_options.get("batch_rows")
        )
        mean = np.empty(len(features))
        std = np.empty(len(features))
        # Each block owns a deterministic RNG sequence. Include block size in the signature.
        for start in range(0, len(features), request.chunk_size):
            stop = min(start + request.chunk_size, len(features))
            samples = self.runtime.native_samples(
                features[start:stop], members, seed + point_offset + start, batch_rows=rows
            )
            mean[start:stop], std[start:stop] = summarize(samples)
        # Independent Dropout draws are not distinct longitudes at a pole.
        # Retain the RNG schedule for every other sample, including near the poles.
        first: dict[tuple[object, bytes], int] = {}
        for i in np.flatnonzero(np.abs(request.latitude_deg.ravel()) == 90):
            key = (request.time_utc.ravel()[i], features[i].tobytes())
            j = first.setdefault(key, int(i))
            mean[i], std[i] = mean[j], std[j]
        return DensityField(
            request,
            VERSION,
            mean.reshape(request.shape),
            density_std_kg_m3=std.reshape(request.shape),
            calculation_metadata={
                **NATIVE_SAMPLING,
                "runtime": self.runtime.version,
                "mc_samples": members,
                "mc_seed": seed,
                "max_batch_rows": rows,
                "actual_batch_rows": min(len(features), request.chunk_size, rows // members)
                * members,
                "chunk_size": request.chunk_size,
                "cache_reuse": False,
                "minute_screening": screening_summaries(drivers),
            },
        )


class TmdOrbitSampler:
    """A single realization of the ensemble mean field for one propagation."""

    def __init__(self, runtime: Runtime, options: Mapping[str, str]) -> None:
        self.runtime = runtime
        self.members = int(options["mc_samples"])
        self.seed = int(options["mc_seed"])
        self._predict: OrbitPredictor | None = None

    @property
    def metadata(self) -> dict[str, object]:
        return {
            "weights_sha256": WEIGHT_SHA256,
            "runtime": self.runtime.version,
            "pole_policy": POLE_POLICY,
            "numpy": np.__version__,
            "mc_samples": self.members,
            "max_batch_rows": self.members,
            "actual_batch_rows": self.members,
            "mc_seed": self.seed,
            "sampling_strategy": "frozen_layer_member_pcg64_v1",
            "feature_algorithm": "author_noDaily_67_v1",
            "std_ddof": 0,
        }

    def calculate(self, request: SimulationRequest, drivers: ModelDrivers) -> DensityField:
        if self._predict is None:
            self._predict = self.runtime.bind_orbit(make_masks(self.members, self.seed))
        samples = self._predict(encode(request, drivers))
        mean, std = summarize(samples)
        return DensityField(request, VERSION, mean, density_std_kg_m3=std)
