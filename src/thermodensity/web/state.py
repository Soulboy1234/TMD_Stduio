"""Console workflow state: one workspace, one background job, rendered results."""

import copy
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from functools import cached_property
from pathlib import Path
from threading import Event, RLock
from typing import Any, cast
from uuid import uuid4

import numpy as np

from thermodensity import APP_NAME, __version__
from thermodensity.compute.comparison import (
    Difference,
    compare_fields,
    compare_perturbations,
    deviation_summary,
    perturbation_summary,
    require_aligned,
    single_deviation,
)
from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import StorageError
from thermodensity.core.files import resolve_portable_path
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.operation import checkpoint, operation_context
from thermodensity.core.schemas import (
    DENSITY_UNIT,
    DensityField,
    DriverInterpolation,
    DriverMode,
    DriverTrace,
    FloatArray,
    QualityPolicy,
)
from thermodensity.core.section import SectionAxis, SectionTimeSeriesRequest
from thermodensity.core.time_series import PointTimeSeriesRequest, inclusive_time_axis
from thermodensity.data.coverage import CoverageState
from thermodensity.data.synchronization import SyncMode, SyncResult
from thermodensity.data.types import FIELDS, Product, TimeWindow
from thermodensity.models.base import ModelMetadata, ModelStatus
from thermodensity.orbit.time_system import utc
from thermodensity.services.desktop_data import (
    BrowseResult,
    SyncOutcome,
    nearest_observation,
)
from thermodensity.services.desktop_workspace import DesktopWorkspace
from thermodensity.services.history_service import HistoryService, SampleGroup, StoredSamples
from thermodensity.services.manual_csv import headings, layout
from thermodensity.services.manual_files import ManualFiles, templates
from thermodensity.services.manual_preview import ManualInput, density_csv, prepare_manual
from thermodensity.services.perturbation_service import (
    PerturbationStats,
    ReferenceInput,
    manual_values,
    perturbation_delta,
    perturbation_stats,
    quiet_request,
    reference_inputs,
    resolve_inputs,
    run_reference,
)
from thermodensity.services.perturbation_store import (
    LoadOutcome,
    PerturbationKind,
    PerturbationStore,
    StoredPerturbation,
)
from thermodensity.services.simulation_service import ManualDriversByModel
from thermodensity.visualization.comparison_labels import model_labels, model_name, named_formula
from thermodensity.visualization.density_map import (
    ColorLimits,
    Projection,
    Scale,
    nearest_grid_point,
    validate_color_limits,
)
from thermodensity.web.input_errors import ApiError as ApiError
from thermodensity.web.input_errors import utc_input, utc_window
from thermodensity.web.jobs import BEGIN_PUBLICATION, Job
from thermodensity.web.library import (
    MAX_COMPARISON_GROUPS,
    MAX_SERIES_CURVES,
    MAX_SERIES_GROUPS,
    RESULT_KINDS,
    ResultEntry,
    ResultKind,
    ResultLibrary,
    record_for,
)
from thermodensity.web.perturbation import curve_payload
from thermodensity.web.preferences import Preferences
from thermodensity.web.provenance import provenance_records
from thermodensity.web.view_options import (
    DIFFERENCE_KEYS,
    DIFFERENCE_VIEW_PREFIX,
    SECTION_PANELS_VIEW,
    SERIES_OVERLAY_VIEW,
    difference_views,
)

logger = logging.getLogger(__name__)
RUNNABLE = {ModelStatus.AVAILABLE, ModelStatus.EXPERIMENTAL}
BROWSE_RESULT_LIMIT = 4
#: 时序与剖面共用的两种可选比较量；扰动值的差值视图与密度同构，但只作用于 Δρ。
DENSITY_QUANTITY = "density"
PERTURBATION_QUANTITY = "perturbation"
MODE_NAMES = {
    DriverMode.AUTOMATIC: "Automatic · 原生或官方",
    DriverMode.DATABASE: "Database · 本地历史库",
    DriverMode.MANUAL: "手动驱动文件",
}
MODE_HELP = {
    DriverMode.AUTOMATIC: (
        "由模型的驱动提供方获取并缓存，不读本工作区 DuckDB；适合无需本地库的快速运行，"
        "上游不可达或限流时该模型会失败，结果取决于提供方版本与缓存。"
    ),
    DriverMode.DATABASE: (
        "只读本工作区 DuckDB 的已同步驱动，缺测是否补齐由“允许 Database 自动补齐”"
        "控制；适合离线、可复现的批量运行，未补齐时缺测会使该模型失败。"
    ),
    DriverMode.MANUAL: (
        "按模型导入 CSV 驱动，不访问网络或本地库；适合固定驱动复现与外部结果对比，"
        "单位、UTC 标签或时窗不符会被拒绝。"
    ),
}
MODEL_MODE_NOTES: dict[str, dict[str, str]] = {
    "tmd_resnet": {
        "database": (
            "从本地历史库读取驱动。需此前 57 小时加 8 分钟的分钟数据，"
            "以及当日前后各 40 天的太阳通量。线性取样还需相应的后继节点。"
            "行星际磁场和太阳风当前缺测或历史整窗无有效值时，默认用双侧观测补缺。"
            "联网补查受自动补齐开关控制。"
        ),
        "manual": (
            "使用手动驱动文件中的两个太阳量和八组分钟驱动，每组含当前值和六段历史均值。"
            "请按模拟时刻准备好单位、时间标签和完整分量。直接使用文件中的值，不再取样或补缺。"
        ),
    },
    "nrlmsis21": {
        "automatic": (
            "pymsis 原生获取 CelesTrak 空间天气 CSV（可用 PYMSIS_SPACE_WEATHER_FILE "
            "指定本地文件），驱动快照由 pymsis 管理。"
        ),
        "database": (
            "读取本地 GFZ Fobs、日 Ap 与 3 小时 ap；F10.7_81d 由 81 个 Fobs 日样本取中心均值。"
        ),
        "manual": ("CSV 需含 F10.7、F10.7_81d、Ap；含 ap_history 时按 storm，仅前三项时按 daily。"),
    },
    "jb2008": {
        "automatic": (
            "优先读取本地 SET 快照，两份文件校验与覆盖都通过才更新缓存；超期或缺失时"
            "按 SET 规则下载。"
        ),
        "database": (
            "只读本地显式归档的 SET SOLFSMY.TXT 与 DTCFILE.TXT（F10.7、S10.7、M10.7、"
            "Y10.7 与 dTc）。"
        ),
        "manual": (
            "CSV 需含 F10.7、F10.7_81d、S10.7、S10.7_81d、M10.7、M10.7_81d、Y10.7、"
            "Y10.7_81d 与 dTc（整数 K）。"
        ),
    },
}
MODEL_OPTION_HELP: dict[str, dict[str, dict[str, Any]]] = {
    "jb2008": {
        "latitude_convention": {
            "default": "geodetic",
            "values": {
                "geodetic": "直传 WGS84 大地纬度，沿用历史基准。内核标定口径待核实。",
                "geocentric": "同一 WGS84 位置转地心纬度，高度不变。仅供敏感性分析。",
            },
        }
    },
    "tmd_resnet": {
        "driver_interpolation": {
            "title": "驱动时间取样",
            "labels": {
                "step": "左保持阶梯",
                "minute_linear": "仅分钟驱动线性插值",
                "linear": "全部驱动线性插值",
            },
            "values": {
                "step": (
                    "当前值保持到下一整分钟，历史均值按原有时间窗口计算，太阳通量按日取值。"
                    "可用于复现旧结果。分钟缺测处理仍单独生效。"
                ),
                "minute_linear": (
                    "八组分钟驱动的当前值和六段历史均值分别在相邻整分钟之间线性插值。"
                    "太阳通量及其居中 81 日均值按协调世界时的自然日取值。分钟缺测处理单独设置。"
                ),
                "linear": (
                    "默认方式。八组分钟驱动和历史均值在相邻整分钟之间插值。"
                    "太阳通量及其居中 81 日均值分别按协调世界时在相邻两天的零点之间插值。"
                    "需要后续观测，最远用到目标日后第 41 天。分钟缺测处理单独设置。"
                ),
            },
        },
        "current_gap": {
            "title": "分钟缺测处理",
            "default": "linear",
            "labels": {"linear": "线性补缺", "error": "缺测时报错"},
            "orbit_values": {
                "linear": (
                    "行星际磁场或太阳风当前分钟缺测或历史整窗无有效值时，"
                    "只查本地同一参数的双侧有效观测，线性补缺。缺少端点时报错，不联网、不外推。"
                    "此项不改变驱动时间取样。"
                ),
            },
            "values": {
                "linear": (
                    "行星际磁场或太阳风当前分钟缺测或历史整窗无有效值时，用同一参数的双侧有效观测"
                    "线性补缺。本地查找不限跨度，允许同步时联网每侧补查最多 7 天，不外推。"
                    "此项不改变驱动时间取样。"
                ),
                "error": (
                    "当前值无效、缺少分钟标签或历史整窗无有效值时停止计算，不补缺。"
                    "仍可对齐全的驱动做时间插值。"
                ),
            },
        },
        "mc_samples": {
            "title": "随机采样次数",
            "default": "30",
            "suffix": " 次",
            "description": (
                "每个位置和时刻重复推理的次数。次数越多，平均密度和标准差通常越稳定，计算也越慢。"
                "标准差表示随机采样的离散程度，不能代表观测误差。"
            ),
        },
        "mc_seed": {
            "title": "随机种子",
            "default": "0",
            "description": (
                "控制随机采样序列。复现实验时请保持种子、采样次数和批量设置一致。"
                "更换种子可检查结果对随机采样的敏感性。"
            ),
        },
        "batch_rows": {
            "title": "推理批量上限",
            "orbit_description": (
                "轨道积分每次计算一个位置，一批包含该位置的全部随机样本。"
                "行数随随机采样次数变化，无需单独设置。"
            ),
            "default_label": "自动选择",
            "suffix": " 行",
            "default_text": (
                "根据任务规模和可用内存自动选择每批推理的行数上限。"
                "无法读取内存信息时采用 32,768 行。每个点占用的行数等于随机采样次数。"
            ),
            "description": (
                "限制每批推理的总行数。每个点占用的行数等于随机采样次数。"
                "降低上限可减少内存占用。复现实验时请选择原运行记录中的批量上限。"
            ),
        },
    },
    "nrlmsis21": {
        "time_sampling": {
            "default": "strict",
            "default_text": "密度模拟默认要求整秒 UTC；轨道模拟使用当前整秒近似。",
            "values": {
                "strict": "请求 UTC 必须是整秒。",
                "previous_second": (
                    "模型时刻向下取整，时间差小于 1 秒；位置、高度和驱动仍取实际请求值。"
                ),
            },
        },
        "geomagnetic_activity": {
            "default": "storm",
            "default_text": (
                "Automatic 与 Database 默认使用 storm（当前及之前约 60 小时的 3 小时 ap"
                " 历史，适合磁暴与扰动期）；Manual 未提供 ap_history 时按 daily 计算。"
            ),
            "values": {
                "daily": (
                    "日 Ap 模式：只用当天日 Ap 一个磁活动水平（pymsis 开关 +1），适合"
                    "常规时段或长序列；无法体现 3 小时尺度扰动，磁暴期与 storm 的差异"
                    "更明显。"
                ),
                "storm": (
                    "风暴模式：用当前及之前约 60 小时的 20 个连续 3 小时 ap（pymsis "
                    "开关 −1），能反映短时磁活动，适合磁暴与扰动期；与 daily 的区别是"
                    "使用 3 小时序列而非单个日值，缺 20 个 bin 会失败。驱动仍按发布分档"
                    "保持到下一个边界，采样间隔小于 3 小时时边界处会有台阶。"
                ),
                "storm_interp": (
                    "风暴模式 + 驱动时间插值：磁活动输入与 storm 完全相同（pymsis "
                    "开关 −1），但把 F10.7、F10.7_81d、日 Ap 与 20 个 3 小时 ap 在相邻"
                    "两个已发布样本之间按请求时刻的进度过渡，采样间隔小于 3 小时时边界"
                    "台阶消失。这是建模选择而非观测，运行记录把各驱动标为 time_linear "
                    "并写明方法；它不放宽缺测、预测与质量策略的判定。"
                ),
            },
        },
    },
}
SYNC_MODES = {
    "full": SyncMode.MANUAL,
    "missing": SyncMode.ONLINE,
    "check": SyncMode.OFFLINE,
}
SYNC_MODE_NAMES = {
    "full": "全量下载",
    "missing": "补全缺失",
    "check": "仅检查覆盖",
}
SYNC_JOB_COLUMNS = (
    "source",
    "product_id",
    "requested_start_utc",
    "requested_end_utc",
    "status",
    "attempts",
    "row_count",
    "error_message",
    "relative_path",
)
SYNC_JOB_NAMES = (
    "来源",
    "产品",
    "开始 UTC",
    "结束 UTC",
    "状态",
    "尝试",
    "记录",
    "错误",
    "原始文件",
)
HISTORY_COLUMNS = (
    "model_name",
    "time_utc",
    "altitude_km",
    "driver_mode",
    "status",
    "task_id",
    "run_id",
)


def _boolean(value: object, label: str) -> bool:
    if not isinstance(value, bool):
        raise ApiError(f"{label} 必须是布尔值")
    return value


def _simulation_output(payload: dict[str, Any]) -> str:
    output = payload.get("output", "global_grid")
    if not isinstance(output, str) or output not in (
        "global_grid",
        "time_series",
        "latitude_time",
        "longitude_time",
    ):
        raise ApiError("模拟输出类型 output 无效")
    return output


def _resolution(payload: dict[str, Any]) -> int:
    resolution = payload.get("resolution_deg", 2)
    if type(resolution) is not int or resolution not in (1, 2, 5):
        raise ApiError("分辨率 resolution_deg 须为整数 5、2 或 1")
    return resolution


def _finite_number(value: object, message: str) -> float:
    """Accept JSON numbers and decimal text, never boolean or null coercion."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise ApiError(message)
    if isinstance(value, str) and "_" in value:
        raise ApiError(message)
    try:
        number = float(value)
    except (ValueError, OverflowError) as error:
        raise ApiError(message) from error
    if not np.isfinite(number):
        raise ApiError(message)
    return number


def _time_step(value: object, message: str) -> timedelta:
    hours = _finite_number(value, message)
    try:
        return timedelta(hours=hours)
    except OverflowError as error:
        raise ApiError("时间步长超出支持范围，请减小小时数", diagnostic=str(error)) from error


def _coordinate(value: object, label: str, limit: int) -> float:
    message = f"请输入有效的{label}（−{limit}° 至 {limit}°）"
    degrees = _finite_number(value, message)
    if not -limit <= degrees <= limit:
        raise ApiError(message)
    return degrees


@dataclass(frozen=True)
class GridOutcome:
    fields: tuple[DensityField, ...]
    records: tuple[dict[str, Any], ...]

    @classmethod
    def restore(cls, history: HistoryService, ids: Sequence[str]) -> "GridOutcome":
        results = []
        for key in ids:
            checkpoint()
            results.append(history.open_grid(key))
        return cls(tuple(field for field, _ in results), tuple(run for _, run in results))

    @property
    def listing_fields(self) -> tuple[DensityField, ...]:
        return self.fields

    def request(self, index: int) -> GridRequest:
        field = self.fields[index]
        return GridRequest(
            field.model_id,
            cast(datetime, field.time_utc.flat[0]),
            float(field.altitude_km.flat[0]),
            GlobalGrid(int(self.records[index]["grid_resolution_deg"])),
        )


@dataclass(frozen=True)
class SeriesOutcome:
    """Use numeric previews for listings and selection checks, full fields for analysis."""

    source: SampleGroup | StoredSamples

    @property
    def listing_fields(self) -> tuple[DensityField, ...]:
        return self.source.fields

    @cached_property
    def samples(self) -> SampleGroup:
        return self.source.load() if isinstance(self.source, StoredSamples) else self.source

    @cached_property
    def summaries(self) -> list[dict[str, Any]]:
        return provenance_records(self.records)

    @property
    def fields(self) -> tuple[DensityField, ...]:
        return self.samples.fields

    @property
    def records(self) -> tuple[dict[str, Any], ...]:
        return self.samples.records

    @property
    def drivers(self) -> tuple[DriverTrace, ...]:
        return self.samples.drivers


@dataclass(frozen=True)
class SectionOutcome(SeriesOutcome):
    axis: SectionAxis
    fixed: float
    resolution_deg: int


@dataclass(frozen=True)
class PerturbationRecord:
    """One model's Δρ plus the quiet reference that produced it.

    ``persisted`` says whether the same array was written under the data root;
    a record restored from disk carries the source run it was validated against.
    Several models share one figure, and the key is the source run ID so a
    later result never overwrites an earlier record for the same model.
    """

    field: DensityField
    delta: FloatArray
    inputs: tuple[ReferenceInput, ...]
    stats: PerturbationStats
    reference_run_id: str | None
    created_at: datetime
    persisted: bool = False

    @property
    def run_id(self) -> str | None:
        return self.field.run_id


def _field_summary(field: DensityField, record: dict[str, Any]) -> dict[str, Any]:
    values = np.asarray(field.density_kg_m3)
    metadata = field.calculation_metadata
    return {
        "model_id": field.model_id,
        "model_name": metadata.get("model_name", field.model_id),
        "model_version": field.model_version,
        "run_id": field.run_id,
        "status": record.get("status"),
        "driver_mode": record.get("driver_mode"),
        "provider_id": record.get("provider_id"),
        "time_utc": cast(datetime, field.time_utc.flat[0]).isoformat(),
        "altitude_km": float(field.altitude_km.flat[0]),
        "shape": list(field.request.shape),
        "minimum": float(np.min(values)),
        "maximum": float(np.max(values)),
        "mean": float(np.mean(values)),
        "median": float(np.median(values)),
        "warnings": list(metadata.get("warnings", ())),
        "cached_from_run_id": record.get("cached_from_run_id"),
    }


def _deviation_notes(
    row: Mapping[str, Any],
    *,
    noun: str = "网格点",
    quantity: str = DENSITY_QUANTITY,
    reference: str = "B",
) -> list[str]:
    """Explain which pairs each deviation family had to exclude, without guessing."""
    total = int(row.get("total_points", 0))
    absolute = int(row.get("absolute_points", 0))
    relative = int(row.get("relative_points", 0))
    excluded = row.get("excluded") or {}
    if total == 0:
        return [f"没有{noun}，偏差指标留空。"]
    notes: list[str] = []
    absolute_reasons: tuple[tuple[str, str], ...]
    if quantity == PERTURBATION_QUANTITY:
        absolute_reasons = (("nonfinite_value", "非有限扰动值"),)
        zero_reference = f"Δρ({reference}) = 0"
    else:
        absolute_reasons = (
            ("nonfinite_density", "非有限密度"),
            ("negative_density", "负密度"),
        )
        zero_reference = f"{reference} = 0"
    if absolute == 0:
        notes.append(f"没有可配对的{noun}，偏差指标留空。")
    elif absolute < total:
        reasons = [
            f"{label} {int(excluded[key])} 点"
            for key, label in absolute_reasons
            if excluded.get(key)
        ]
        suffix = f"（{'、'.join(reasons)}）" if reasons else ""
        notes.append(f"绝对偏差屏蔽 {total - absolute} 点{suffix}。")
    if absolute > 0 and relative == 0:
        reasons = []
        if excluded.get("zero_reference"):
            reasons.append(f"{zero_reference} 的 {int(excluded['zero_reference'])} 点")
        if excluded.get("nonfinite_relative"):
            reasons.append(f"百分比溢出的 {int(excluded['nonfinite_relative'])} 点")
        suffix = f"：{'、'.join(reasons)}" if reasons else ""
        notes.append(f"没有可用于相对偏差的点{suffix}，相对指标留空。")
    elif relative < absolute:
        reasons = []
        if excluded.get("zero_reference"):
            reasons.append(f"{zero_reference} 的 {int(excluded['zero_reference'])} 点")
        if excluded.get("nonfinite_relative"):
            reasons.append(f"百分比溢出的 {int(excluded['nonfinite_relative'])} 点")
        suffix = f"（{'、'.join(reasons)}）" if reasons else ""
        notes.append(f"相对偏差比绝对偏差少 {absolute - relative} 点{suffix}。")
    return notes


def _label_deviations(
    analysis: dict[str, Any], labels: Sequence[str], *, noun: str = "网格点"
) -> None:
    """Label the rows and describe the same reference for all three comparison pages."""
    analysis["reference"]["label"] = labels[1]
    for row, label in zip(analysis["rows"], labels, strict=True):
        row["label"] = label
    formulas = analysis["formula"]
    analysis["messages"].append(
        f"参照模型 · {labels[1]}。绝对偏差 = {named_formula(formulas['absolute'], labels)}，"
        f"相对偏差 = {named_formula(formulas['relative'], labels)}。"
    )
    analysis["messages"].extend(
        _deviation_notes(
            analysis["rows"][0],
            noun=noun,
            quantity=analysis.get("quantity", DENSITY_QUANTITY),
            reference=labels[1],
        )
    )


def _deviation_text(value: float | None, *, percent: bool = False) -> str:
    """Fixed-format one point deviation; an undefined formula prints an em dash."""
    if value is None or not np.isfinite(value):
        return "—"
    return f"{value:+.4f}" if percent else f"{value:+.6e}"


def _constant_text(inputs: Sequence[ReferenceInput]) -> str:
    """The quiet constants actually used, marking derived entries."""
    return "、".join(
        f"{item.name}={item.value:g}"
        if item.derived_from is None
        else f"{item.name}={item.value:g}（随 {item.derived_from}）"
        for item in inputs
    )


class StudioState:
    def __init__(
        self,
        settings: AppSettings,
        preferences: Preferences,
        workspace: DesktopWorkspace,
    ) -> None:
        self.settings = settings
        self.preferences = preferences
        self.workspace = workspace
        self.manual_files = ManualFiles(settings.data_root)
        # A different generation even if a tab switches away and then reopens
        # the same data root, or opens a backup with identical persisted IDs.
        self.workspace_id = uuid4().hex
        self.grid: GridOutcome | None = None
        self.series: SeriesOutcome | None = None
        self.section: SectionOutcome | None = None
        #: Keyed by source run ID: the same model can appear in several groups.
        self.perturbations: dict[str, PerturbationRecord] = {}
        self.perturbation_store = PerturbationStore(
            settings.data_root / "perturbations",
            reference_lookup=workspace.history.reference_metadata,
        )
        self.library = ResultLibrary()
        # Complete records, not the display table truncated at 1,000 rows.
        self._browse_results: dict[str, BrowseResult] = {}
        self.browse_result: BrowseResult | None = None
        self._job: Job | None = None
        self._lock = RLock()
        self._shutdown: Any = None
        # Only older clients omit the ordered run IDs sent with each rendered view.
        self._legacy_sample_ids: dict[bool, list[str]] = {}
        self._globe_cache: dict[tuple[Any, ...], dict[str, Any]] = {}
        self.last_output = "grid"
        self._restore_groups()

    # ---------------------------------------------------------------- metadata

    def _ordered_models(self) -> list[ModelMetadata]:
        disabled = self.preferences.disabled("models")
        return sorted(
            self.workspace.simulation.models.registry.metadata(),
            key=lambda m: (
                m.status not in RUNNABLE or m.model_id in disabled,
                m.status not in RUNNABLE,
            ),
        )

    def bootstrap(self) -> dict[str, Any]:
        with self._lock:
            return self._bootstrap()

    def _bootstrap(self) -> dict[str, Any]:
        workspace = self.workspace
        workspace_id = self.workspace_id
        settings = self.settings
        metadata = self._ordered_models()
        disabled_models = self.preferences.disabled("models")
        disabled_sources = self.preferences.disabled("sources")
        return {
            "app_name": APP_NAME,
            "version": __version__,
            "workspace_id": workspace_id,
            "data_root": str(settings.data_root),
            "log_dir": str(settings.log_dir),
            "pinned": self.preferences.root_pinned,
            "preferences": self.preferences.as_dict(),
            "models": [self._model_payload(item, disabled_models) for item in metadata],
            "products": [
                {
                    "source": product.source,
                    "product_id": product.product_id,
                    "cadence_seconds": product.cadence_seconds,
                    "parameters": list(product.parameters),
                }
                for product in workspace.data.products
            ],
            "fields": [
                {"name": name, "unit": field.unit} for name, field in sorted(FIELDS.items())
            ],
            "modes": {mode.value: title for mode, title in MODE_NAMES.items()},
            "mode_help": {mode.value: MODE_HELP.get(mode, "") for mode in MODE_NAMES},
            "auto_sync": self.preferences.auto_sync,
            "parameter_order": list(self.preferences.parameter_order),
            "disabled_models": sorted(disabled_models),
            "disabled_sources": sorted(disabled_sources),
            "defaults": self._defaults(),
        }

    @staticmethod
    def _model_payload(meta: ModelMetadata, disabled: set[str]) -> dict[str, Any]:
        return {
            "id": meta.model_id,
            "name": meta.model_name,
            "version": meta.model_version,
            "package_name": meta.package_name,
            "package_version": meta.package_version,
            "status": str(meta.status),
            "license_status": meta.license_status,
            "validation_status": meta.validation_status,
            "altitude": list(meta.valid_altitude_range) if meta.valid_altitude_range else None,
            "modes": sorted(str(mode) for mode in meta.supported_driver_modes),
            "default_mode": str(meta.default_driver_mode),
            "driver_interpolations": list(meta.driver_interpolations),
            "default_database_interpolation": meta.default_database_interpolation,
            "options": {name: list(values) for name, values in meta.model_options.items()},
            "mode_notes": MODEL_MODE_NOTES.get(meta.model_id, {}),
            "option_help": {
                name: MODEL_OPTION_HELP[meta.model_id][name]
                for name in (*meta.model_options, "driver_interpolation")
                if name in MODEL_OPTION_HELP.get(meta.model_id, {})
            },
            "manual_columns": {
                r.name: headings(r) for r in (*meta.required_drivers, *meta.optional_drivers)
            },
            "required_drivers": [
                {"name": item.name, "unit": item.unit, "description": item.description}
                for item in meta.required_drivers
            ],
            "optional_drivers": [
                {"name": item.name, "unit": item.unit, "description": item.description}
                for item in meta.optional_drivers
            ],
            "source_code": meta.source_code,
            "reference": meta.reference,
            "native_automatic": meta.native_automatic_supported,
            "driver_provider": meta.driver_provider,
            "runnable": meta.status in RUNNABLE,
            "enabled": meta.model_id not in disabled and meta.status in RUNNABLE,
        }

    @staticmethod
    def _defaults() -> dict[str, Any]:
        day = datetime.now(UTC).date().isoformat()
        return {
            "time": f"{day}T00:00:00Z",
            "series_end": f"{day}T23:00:00Z",
            "series_step_hours": 1,
            "altitude_km": 400.0,
            "resolution_deg": 2,
            "latitude": 0.0,
            "longitude": 0.0,
        }

    # ------------------------------------------------------------------- jobs

    def _start(self, kind: str, operation: Any) -> Job:
        with self._lock:
            if self._job is not None and self._job.active:
                raise ApiError("已有后台任务在运行，请先等待完成或取消", 409)
            job = Job(kind, operation)
            self._job = job
        job.start()
        return job

    def job_view(self, job_id: str | None = None) -> dict[str, Any] | None:
        job = self._job
        if job is None or (job_id is not None and job.id != job_id):
            return None
        return job.view()

    def ensure_idle(self, *, kind: str | None = None) -> None:
        with self._lock:
            job = self._job
        if job is not None and job.active and (kind is None or job.kind == kind):
            raise ApiError("后台任务运行中，请稍后再试", 409)

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        job = self._job
        if job is None or job.id != job_id:
            raise ApiError("找不到该任务", 404)
        if not job.cancel():
            raise ApiError("任务已进入提交阶段、正在取消或已结束，无法取消", 409)
        return job.view()

    def bind_shutdown(self, callback: Any) -> None:
        self._shutdown = callback

    def shutdown(self) -> None:
        if self._shutdown is not None:
            self._shutdown()

    # ---------------------------------------------------------------- library

    def _remember(self, kind: ResultKind, outcome: Any) -> None:
        if kind == "grid":
            self._legacy_sample_ids.clear()
        group_id = f"{kind}-{uuid4().hex}"
        created = datetime.now(UTC)
        section = None
        if isinstance(outcome, SectionOutcome):
            section = dict(
                axis=outcome.axis, fixed=outcome.fixed, resolution_deg=outcome.resolution_deg
            )
        self.workspace.history.save_group(kind, group_id, created, outcome.fields, section)
        self.library.add(kind, outcome, result_id=group_id, created_at=created)

    def _read_group(
        self, group: dict[str, Any], *, restoring: bool = False
    ) -> GridOutcome | SeriesOutcome:
        """Read the candidate without changing the retained or active selection."""
        history = self.workspace.history
        ids = group["ids"]
        kind = group["kind"]
        outcome: GridOutcome | SeriesOutcome
        if kind == "grid":
            outcome = GridOutcome.restore(history, ids)
        else:
            samples = history.stored_samples(ids)
            if kind == "series":
                outcome = SeriesOutcome(samples)
            else:
                outcome = SectionOutcome(samples, **json.loads(group["section_info"]))
            # Validate the first visible group and explicit history opens before
            # publishing them. A damaged driver must not displace a good result.
            if not restoring or not self.library:
                _ = outcome.samples
        return outcome

    def _load_group(self, group: dict[str, Any], *, restoring: bool = False) -> ResultEntry:
        return self.library.add(
            group["kind"],
            self._read_group(group, restoring=restoring),
            result_id=group["group_id"],
            created_at=group["created_at"],
            oldest=restoring,
        )

    def _restore_groups(self) -> None:
        # The repository returns the newest groups first across all kinds.
        for group in self.workspace.history.groups(self.library.retention):
            try:
                entry = self._load_group(group, restoring=True)
            except Exception:
                logger.exception("无法恢复密度结果组 %s", group["group_id"])
                continue
            if getattr(self, entry.kind) is None:
                setattr(self, entry.kind, entry.outcome)
            if len(self.library) == 1:
                self.last_output = entry.kind

    def library_payload(self, kind: str) -> dict[str, Any]:
        if kind not in RESULT_KINDS:
            raise ApiError("未知结果类型")
        with self._lock:
            workspace_id = self.workspace_id
            entries = self.library.entries(kind)
            current = getattr(self, kind)
        return {
            "kind": kind,
            "workspace_id": workspace_id,
            "current_id": next((e.result_id for e in entries if e.outcome is current), None),
            "retention": self.library.retention,
            "results": [entry.payload() for entry in entries],
            "note": (
                f"每类列出最近 {self.library.retention} 组结果。"
                "更早的记录见 Studio设置 → 运行历史。"
            ),
            "limits": {
                "max_compare_groups": MAX_COMPARISON_GROUPS,
                "max_series_groups": MAX_SERIES_GROUPS,
                "max_series_curves": MAX_SERIES_CURVES,
            },
        }

    def select_result(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Activate a retained group for rendering, sampling, drivers and export."""
        self.ensure_idle()
        entry = (
            self._selection_entry(payload, kinds=RESULT_KINDS)
            if "workspace_id" in payload or "run_ids" in payload
            else self.library.get(str(payload.get("result_id", "")))
        )
        if entry is None:
            raise ApiError("所选结果组不存在，请刷新")
        # Finish the potentially slow read before changing the active result.
        if isinstance(entry.outcome, SeriesOutcome):
            _ = entry.outcome.samples
        with self._lock:
            self.ensure_idle()
            if self.library.get(entry.result_id) is not entry:
                raise ApiError("所选结果组已失效，请刷新", 409)
            setattr(self, entry.kind, entry.outcome)
            self.last_output = entry.kind
            self._legacy_sample_ids.clear()
            self._globe_cache.clear()
            self.perturbations.clear()
            return self.results(entry.kind)

    def manage_results(
        self,
        payload: dict[str, Any],
        *,
        restore: bool = False,
        purge: bool = False,
        cancelled: Event | None = None,
    ) -> dict[str, Any]:
        # Trash/restore and starting a reference job must not both pass an
        # idle check for the same group. Purge already owns the active job.
        if purge:
            return self._manage_results(payload, restore, purge, cancelled)
        with self._lock:
            self.ensure_idle()
            return self._manage_results(payload, restore, purge, cancelled)

    def _manage_results(
        self, payload: dict[str, Any], restore: bool, purge: bool, cancelled: Event | None
    ) -> dict[str, Any]:
        kind = str(payload.get("kind", "model"))
        ids = payload.get("run_ids", [])
        if payload.get("result_ids"):
            self._download_selection(payload["result_ids"])
            if kind != "model" or restore or purge:
                raise ApiError("结果组只用于密度结果删除")
            entries = [self.library.get(str(key)) for key in payload["result_ids"]]
            if any(entry is None for entry in entries):
                raise ApiError("所选结果组不存在，请刷新")
            ids = list(
                dict.fromkeys(run_id for entry in entries if entry for run_id in entry.run_ids)
            )
        if not isinstance(ids, list) or not all(isinstance(key, str) for key in ids):
            raise ApiError("请选择结果 ID")
        if purge and payload.get("confirm") != "permanently_delete":
            raise ApiError("彻底删除不可恢复，必须确认后操作")
        if "selection" in payload:
            if not purge or set(payload) != {"selection", "confirm"}:
                raise ApiError("彻底删除选择无效")
            result = self.workspace.results.purge_selection(
                payload["selection"], cancelled or Event()
            )
            # Only density runs participate in the in-memory result library.
            kind, ids = "model", result["selection"].get("model", [])
            if not ids:
                return result
        elif purge:
            result = self.workspace.results.purge(kind, ids, cancelled or Event())
        elif restore:
            result = self.workspace.results.restore(kind, ids)
            ids = result["restored"]
            if not ids:
                return result
        else:
            result = self.workspace.results.trash(kind, ids)
        if kind == "model":
            if purge:
                self.library.forget_runs(set(ids))
            elif restore:
                deleted = {
                    item["run_id"]
                    for item in self.workspace.results.list_trash()
                    if item["kind"] == "model"
                }
                self.library.restore_runs(set(ids), deleted)
                for group in self.workspace.history.groups(self.library.retention):
                    if set(ids).intersection(group["ids"]) and not self.library.get(
                        group["group_id"]
                    ):
                        try:
                            self._load_group(group)
                        except Exception:
                            logger.exception("无法恢复密度结果组 %s", group["group_id"])
            else:
                self.library.remove_runs(set(ids))
            for attr in ("grid", "series", "section"):
                retained = self.library.entries(attr)
                current = getattr(self, attr)
                if current is None or any(str(f.run_id) in ids for f in current.listing_fields):
                    setattr(self, attr, retained[0].outcome if retained else None)
            if getattr(self, self.last_output, None) is None:
                self.last_output = next(
                    (k for k in RESULT_KINDS if getattr(self, k) is not None), self.last_output
                )
            self._globe_cache.clear()
            self._legacy_sample_ids.clear()
            self.perturbations.clear()
        return result

    def start_result_purge(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.ensure_idle()
        if payload.get("confirm") != "permanently_delete":
            raise ApiError("彻底删除不可恢复，必须确认后操作")
        frozen = copy.deepcopy(payload)

        def operation(report: Any, cancelled: Event) -> dict[str, Any]:
            report("核对回收站选择及共享文件引用，准备彻底删除")
            return self.manage_results(frozen, purge=True, cancelled=cancelled)

        return self._start("result_purge", operation).view()

    @staticmethod
    def _download_selection(selected: Any) -> None:
        if (
            not isinstance(selected, list)
            or len(selected) > 24
            or not all(isinstance(key, str) for key in selected)
            or len(set(selected)) != len(selected)
        ):
            raise ApiError("结果组选择无效，最多 24 组")

    def start_result_download(self, payload: dict[str, Any]) -> dict[str, Any]:
        # Resolve the whole selection and register the job before another tab
        # can switch workspaces or remove an entry from the result library.
        with self._lock:
            self.ensure_idle()
            return self._start_result_download(payload)

    def _start_result_download(self, payload: dict[str, Any]) -> dict[str, Any]:
        from thermodensity.services.result_archive import ResultArchiveService

        if payload.get("source") == "browse":
            result = self._selected_browse(payload)
            if result is None or result.records.empty:
                raise ApiError("请先查询环境记录")
            archive_service = ResultArchiveService(self.settings.data_root)
            return self._start(
                "result_download",
                lambda _report, cancelled: archive_service.export_observations(
                    result.records, cancelled
                ),
            ).view()
        selected = payload.get("result_ids", [])
        self._download_selection(selected)
        entries = [self.library.get(str(key)) for key in selected]
        if any(entry is None for entry in entries):
            raise ApiError("结果组不存在，请刷新")
        if "workspace_id" in payload or "run_ids" in payload:
            if payload.get("workspace_id") != self.workspace_id:
                raise ApiError("工作区已变更，请刷新页面并重新选择结果组", 409)
            expected = [run for entry in entries if entry for run in entry.run_ids]
            if not expected or payload.get("run_ids") != expected:
                raise ApiError("下载结果组与源运行不匹配，请重新选择", 409)
            if any(entry and entry.kind != payload.get("kind") for entry in entries):
                raise ApiError("下载类型与结果组不一致，请重新选择", 409)
        if entries:
            outcomes = [entry.outcome for entry in entries if entry]
        else:
            kind = str(payload.get("kind", self.last_output))
            if kind in ("series", "section"):
                # Legacy clients supplied just the kind, never an empty list.
                retained = self.library.entries(cast(ResultKind, kind))
                if (
                    "result_ids" in payload
                    or len(retained) != 1
                    or retained[0].outcome is not getattr(self, kind)
                ):
                    raise ApiError("请指定下载的时序或剖面结果组")
            outcomes = [getattr(self, kind, None)] if kind in RESULT_KINDS else []
        run_ids = {f.run_id for outcome in outcomes if outcome for f in outcome.listing_fields}
        if not run_ids:
            raise ApiError("没有可下载的结果")
        service = ResultArchiveService(self.settings.data_root)

        pair = payload.get("pair", [])
        if (
            not isinstance(pair, list)
            or len(pair) not in (0, 2)
            or not all(isinstance(r, str) for r in pair)
        ):
            raise ApiError("比较结果选择无效")
        paired = [self._parse_result_ref(ref, listing=True)[1] for ref in pair]
        if any(field.run_id not in run_ids for field in paired):
            raise ApiError("比较对象不在下载结果组内")
        view = payload.get("view", {})
        perturb_store = self.perturbation_store

        def operation(report: Any, cancelled: Event) -> dict[str, Any]:
            with operation_context(report, cancelled):
                fields = tuple(f for outcome in outcomes if outcome for f in outcome.fields)
                records = tuple(r for outcome in outcomes if outcome for r in outcome.records)
                checkpoint()
            extras: dict[str, Any] = {"view": view, "drivers": [], "perturbations": []}
            deltas = {}
            for outcome in outcomes:
                if not outcome:
                    continue
                extras["drivers"].extend(asdict(t) for t in getattr(outcome, "drivers", ()))
                if not isinstance(outcome, SeriesOutcome):
                    continue
                for field in outcome.fields:
                    loaded = perturb_store.load(
                        field,
                        "section" if isinstance(outcome, SectionOutcome) else "series",
                        axis=outcome.axis if isinstance(outcome, SectionOutcome) else None,
                        fixed=outcome.fixed if isinstance(outcome, SectionOutcome) else None,
                        resolution_deg=outcome.resolution_deg
                        if isinstance(outcome, SectionOutcome)
                        else None,
                    )
                    record = self.perturbations.get(self._perturbation_key(field))
                    if record is None and loaded.record:
                        record = self._record_from_stored(field, loaded.record)
                    if loaded.problem:
                        extras.setdefault("warnings", []).append(loaded.problem)
                    if record:
                        deltas[field.run_id] = record.delta
                        extras["perturbations"].append(
                            {
                                "run_id": field.run_id,
                                "delta_density_kg_m3": record.delta,
                                "formula": "current density minus quiet reference density",
                                "reference_run_id": record.reference_run_id,
                                "reference_inputs": [asdict(v) for v in record.inputs],
                                "stats": asdict(record.stats),
                            }
                        )
            if paired:
                a, b = paired
                quantity = view.get("quantity", "density") if isinstance(view, dict) else "density"
                comparison = {
                    "a_run_id": a.run_id,
                    "b_run_id": b.run_id,
                    "quantity": quantity,
                    "sampling": "same original UTC and coordinates; no interpolation",
                }
                try:
                    require_aligned(a, b)
                except ValueError as error:
                    comparison.update(aligned=False, reason=str(error), differences=[])
                else:
                    if quantity == "perturbation":
                        if a.run_id not in deltas or b.run_id not in deltas:
                            comparison.update(
                                aligned=True, reason="missing saved perturbation", differences=[]
                            )
                            differences: tuple[Difference, ...] = ()
                        else:
                            differences = compare_perturbations(deltas[a.run_id], deltas[b.run_id])
                    else:
                        differences = compare_fields(a, b)
                    comparison.update(aligned=True, differences=[asdict(d) for d in differences])
                extras["comparison"] = comparison
            return service.export(fields, records, cancelled, extras=extras)

        return self._start("result_download", operation).view()

    @staticmethod
    def _result_ref(entry: ResultEntry, field: DensityField) -> str:
        return f"{entry.result_id}:{field.model_id}"

    def _parse_result_ref(
        self, ref: str, *, listing: bool = False
    ) -> tuple[ResultEntry, DensityField]:
        result_id, separator, model_id = ref.partition(":")
        if not separator or not result_id.strip() or not model_id.strip():
            raise ApiError("结果引用应为“结果组 ID:模型 ID”")
        entry = self.library.get(result_id.strip())
        if entry is None:
            raise ApiError("结果组不存在或已被新的运行替换，请刷新结果列表")
        field = entry.field(model_id.strip(), listing=listing)
        if field is None:
            raise ApiError("所选结果组不包含该模型")
        return entry, field

    @staticmethod
    def _require_same_grid(left: DensityField, right: DensityField) -> None:
        if left.request.shape != right.request.shape:
            raise ApiError("比较要求相同的网格分辨率与格点数量")
        if not (
            np.array_equal(left.latitude_deg, right.latitude_deg)
            and np.array_equal(left.longitude_deg, right.longitude_deg)
        ):
            raise ApiError("比较要求相同的经纬度格点与顺序")

    @staticmethod
    def _same_time_altitude(left: DensityField, right: DensityField) -> bool:
        return bool(
            np.array_equal(left.time_utc, right.time_utc)
            and np.array_equal(left.altitude_km, right.altitude_km)
        )

    def _comparison_selection(
        self, query: Mapping[str, str]
    ) -> tuple[tuple[DensityField, ...], tuple[ResultEntry, ...], dict[str, str], list[str]]:
        """Resolve the two manually picked grid results, or default to the newest group."""
        first = str(query.get("a") or "").strip()
        second = str(query.get("b") or "").strip()
        notes: list[str] = []
        if first and second:
            entry_a, field_a = self._parse_result_ref(first)
            entry_b, field_b = self._parse_result_ref(second)
            for entry in (entry_a, entry_b):
                if entry.kind != "grid":
                    raise ApiError("多模型比较只接受全球网格结果")
            self._require_same_grid(field_a, field_b)
            return (field_a, field_b), (entry_a, entry_b), {"a": first, "b": second}, notes
        if first:
            entry_a, field_a = self._parse_result_ref(first)
            if entry_a.kind != "grid":
                raise ApiError("多模型比较只接受全球网格结果")
            notes.append("只选择了结果 A；选择结果 B 后可查看差值与并列图。")
            return (field_a,), (entry_a,), {"a": first, "b": ""}, notes
        if second:
            raise ApiError("请先选择结果 A，再选择结果 B")

        entries = self.library.entries("grid")
        if not entries:
            return (
                (),
                (),
                {"a": "", "b": ""},
                ["运行全球模拟或从历史打开结果后，可从保留结果中选择比较对象"],
            )
        entry = entries[0]
        fields = entry.fields[:2]
        return (
            fields,
            tuple(entry for _field in fields),
            {
                "a": self._result_ref(entry, fields[0]),
                "b": self._result_ref(entry, fields[1]) if len(fields) > 1 else "",
            },
            notes,
        )

    @staticmethod
    def _field_caption(field: DensityField, name: str) -> str:
        moment = cast(datetime, field.time_utc.flat[0])
        return f"{name}\n{moment:%Y-%m-%d %H:%M}Z · {float(field.altitude_km.flat[0]):g} km"

    def _comparison_titles(
        self, fields: Sequence[DensityField]
    ) -> tuple[list[str] | None, str | None]:
        """Cross-group panels caption each group's own UTC and altitude.

        标题进 PNG，只用拉丁字符：matplotlib 默认字体没有中文字形，中文解释
        留在诊断行（``map_view`` 未对齐时会写明「只并列展示，不计算差值」）。
        """
        if len(fields) < 2 or self._same_time_altitude(fields[0], fields[1]):
            return None, None
        return (
            [
                self._field_caption(field, name)
                for field, name in zip(fields, model_labels(fields), strict=True)
            ],
            "Cross-group comparison · UTC and altitude per panel",
        )

    def _grid_request(self, field: DensityField) -> GridRequest:
        """Rebuild the grid geometry from the field shape for map edges."""
        shape = field.request.shape
        if len(shape) != 2:
            raise ApiError("比较页只接受全球网格结果")
        for resolution in (1, 2, 5):
            grid = GlobalGrid(resolution)
            if grid.shape == shape:
                return GridRequest(
                    field.model_id,
                    cast(datetime, field.time_utc.flat[0]),
                    float(field.altitude_km.flat[0]),
                    grid,
                )
        raise ApiError(f"无法从结果形状 {shape} 还原全球网格")

    def _aligned(self, fields: Sequence[DensityField]) -> bool:
        if len(fields) != 2:
            return False
        try:
            require_aligned(fields[0], fields[1])
        except ValueError:
            return False
        return True

    # ---------------------------------------------------------------- requests

    def _metadata(self) -> dict[str, ModelMetadata]:
        return {
            item.model_id: item for item in self.workspace.simulation.models.registry.metadata()
        }

    def _quality(self, payload: dict[str, Any]) -> QualityPolicy:
        quality = payload.get("quality")
        if quality is None:
            return QualityPolicy()
        allowed = {"allow_provisional", "allow_unknown", "allow_interpolated", "allow_predicted"}
        if not isinstance(quality, dict) or quality.keys() - allowed:
            raise ApiError("驱动质量策略 quality 必须是仅包含已知开关的对象")
        return QualityPolicy(**{k: _boolean(v, f"quality.{k}") for k, v in quality.items()})

    def _allow_sync(self, payload: dict[str, Any]) -> bool:
        requested = _boolean(payload.get("synchronize", True), "synchronize")
        return requested and self.preferences.auto_sync

    @staticmethod
    def _interpolation(options: Mapping[str, str]) -> DriverInterpolation:
        """NRLMSIS carries its driver time mapping in the geomagnetic activity option."""
        if options.get("geomagnetic_activity") == "storm_interp":
            return DriverInterpolation.LINEAR
        return DriverInterpolation.STEP

    def _selected_models(
        self, payload: dict[str, Any], *, manual_only: bool = False
    ) -> list[tuple[str, DriverMode, dict[str, str], float, DriverInterpolation]]:
        entries = payload.get("models")
        if not isinstance(entries, list) or not entries:
            raise ApiError("请选择至少一个模型")
        metadata = self._metadata()
        disabled = self.preferences.disabled("models")
        altitude = _finite_number(payload.get("altitude_km", 400.0), "高度 altitude_km 无效")
        selected = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise ApiError("模型参数格式错误")
            model_id = str(entry.get("model", ""))
            meta = metadata.get(model_id)
            if meta is None:
                raise ApiError(f"未知模型 {model_id}")
            if meta.status not in RUNNABLE or model_id in disabled:
                raise ApiError(f"模型 {meta.model_name} 未启用或不可运行")
            try:
                mode = DriverMode(str(entry.get("mode", meta.default_driver_mode)))
            except ValueError as error:
                raise ApiError(f"{meta.model_name} 的驱动模式无效") from error
            if mode not in meta.supported_driver_modes:
                raise ApiError(f"{meta.model_name} 不支持 {mode} 模式")
            if manual_only and mode != DriverMode.MANUAL:
                continue
            raw_options = entry.get("options", {})
            if not isinstance(raw_options, dict) or any(
                type(v) not in (str, int) for v in raw_options.values()
            ):
                raise ApiError(f"{meta.model_name} 的模型选项 options 无效")
            options = {k: str(v) for k, v in raw_options.items()}
            interpolation = self._interpolation(options)
            if model_id == "tmd_resnet" and mode == DriverMode.DATABASE:
                try:
                    interpolation = DriverInterpolation(
                        entry.get("driver_interpolation", meta.default_database_interpolation)
                    )
                except ValueError as error:
                    raise ApiError("驱动时间取样选项无效") from error
            elif "driver_interpolation" in entry:
                raise ApiError("仅 TMD 本地历史库支持单独设置驱动时间取样")
            if interpolation not in meta.driver_interpolations:
                raise ApiError(f"{meta.model_name} 不支持驱动时间插值（{interpolation}）")
            if interpolation != DriverInterpolation.STEP and mode == DriverMode.MANUAL:
                raise ApiError(
                    f"{meta.model_name} 的 Manual 模式不使用 storm_interp，请直接提供插值后的驱动值"
                )
            for key, value in options.items():
                if value not in meta.model_options.get(key, ()):
                    raise ApiError(f"{meta.model_name} 的模型选项 {key} 无效")
            bounds = meta.valid_altitude_range
            if bounds and not bounds[0] <= altitude <= bounds[1]:
                raise ApiError(
                    f"{meta.model_name} 高度为 {altitude:g} km，"
                    f"允许范围 {bounds[0]:g}–{bounds[1]:g} km"
                )
            selected.append((model_id, mode, options, altitude, interpolation))
        if not selected:
            raise ApiError("请选择使用 Manual 的模型" if manual_only else "请选择至少一个模型")
        if len({item[0] for item in selected}) != len(selected):
            raise ApiError("同一模型只能选择一次")
        return selected

    def _manual_path(
        self,
        payload: dict[str, Any],
        requests: Sequence[GridRequest | PointTimeSeriesRequest | SectionTimeSeriesRequest],
    ) -> ManualInput:
        """Persist an upload only after validating the simulation coordinates."""
        if "manual_files" in payload:
            return self.manual_files.bind(
                payload, {r.model for r in requests if r.driver_mode == DriverMode.MANUAL}
            )
        manual = payload.get("manual")
        if not isinstance(manual, dict):
            count = sum(item.driver_mode == DriverMode.MANUAL for item in requests)
            if count:
                raise ApiError(f"{count} 个模型使用 Manual 模式，需要选择 CSV 或兼容旧版驱动 JSON")
            return None
        content = manual.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ApiError("驱动文件为空")
        filename = Path(str(manual.get("filename", "drivers.json"))).name
        if not filename.lower().endswith(".json"):
            filename += ".json"
        directory = self.settings.data_root / "raw" / "manual"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{uuid4().hex}-{filename}"
        path.write_text(content, encoding="utf-8")
        return path

    def _grid_requests(self, payload: dict[str, Any]) -> list[GridRequest]:
        time = utc_input(payload.get("time", ""))
        resolution = _resolution(payload)
        policy = self._quality(payload)
        allow_sync = self._allow_sync(payload)
        return [
            GridRequest(
                model,
                time,
                altitude,
                GlobalGrid(resolution),
                driver_mode=mode,
                quality_policy=policy,
                driver_interpolation=interpolation,
                synchronize=mode == DriverMode.DATABASE
                and self._database_sync_allowed(model, allow_sync),
                model_options=options,
            )
            for model, mode, options, altitude, interpolation in self._selected_models(payload)
        ]

    def _series_requests(self, payload: dict[str, Any]) -> list[PointTimeSeriesRequest]:
        series = payload.get("series")
        if not isinstance(series, dict):
            raise ApiError("缺少时间序列参数")
        end = utc_input(series.get("end", ""), "UTC 结束时间无效")
        step = _time_step(series.get("step_hours", 1), "时间步长无效")
        start = utc_input(payload.get("time", ""), "UTC 开始时间无效")
        latitude = _coordinate(series.get("latitude", 0.0), "纬度", 90)
        longitude = _coordinate(series.get("longitude", 0.0), "经度", 180)
        policy = self._quality(payload)
        allow_sync = self._allow_sync(payload)
        requests = []
        for model, mode, options, altitude, interpolation in self._selected_models(payload):
            try:
                requests.append(
                    PointTimeSeriesRequest(
                        model,
                        start,
                        end,
                        step,
                        altitude,
                        latitude,
                        longitude,
                        driver_mode=mode,
                        quality_policy=policy,
                        driver_interpolation=interpolation,
                        synchronize=mode == DriverMode.DATABASE
                        and self._database_sync_allowed(model, allow_sync),
                        model_options=options,
                    )
                )
            except ValueError as error:
                raise ApiError(f"{model}: {error}") from error
        return requests

    def _section_requests(
        self, payload: dict[str, Any], output: str
    ) -> list[SectionTimeSeriesRequest]:
        section = payload.get("section")
        if not isinstance(section, dict):
            raise ApiError("缺少时变剖面参数")
        end = utc_input(section.get("end", ""), "UTC 结束时间无效")
        step = _time_step(section.get("step_hours", 1), "时变剖面参数无效，请检查步长")
        resolution = _resolution(section)
        start = utc_input(payload.get("time", ""), "UTC 开始时间无效")
        axis: SectionAxis = "latitude" if output == "latitude_time" else "longitude"
        fixed = (
            _coordinate(section.get("fixed"), "固定经度", 180)
            if axis == "latitude"
            else _coordinate(section.get("fixed"), "固定纬度", 90)
        )
        policy = self._quality(payload)
        allow_sync = self._allow_sync(payload)
        requests = []
        for model, mode, options, altitude, interpolation in self._selected_models(payload):
            try:
                requests.append(
                    SectionTimeSeriesRequest(
                        model,
                        start,
                        end,
                        step,
                        altitude,
                        axis,
                        fixed,
                        resolution,
                        driver_mode=mode,
                        quality_policy=policy,
                        driver_interpolation=interpolation,
                        synchronize=mode == DriverMode.DATABASE
                        and self._database_sync_allowed(model, allow_sync),
                        model_options=options,
                    )
                )
            except ValueError as error:
                raise ApiError(f"{model}: {error}") from error
        return requests

    # ------------------------------------------------------------- simulation

    def start_simulation(self, payload: dict[str, Any]) -> dict[str, Any]:
        output = _simulation_output(payload)
        if output == "time_series":
            series = self._series_requests(payload)
            path = self._manual_path(payload, series)
            job = self._start("series", self._series_operation(series, path))
        elif output in {"latitude_time", "longitude_time"}:
            section = self._section_requests(payload, output)
            path = self._manual_path(payload, section)
            job = self._start("section", self._section_operation(section, path))
        else:
            grid = self._grid_requests(payload)
            path = self._manual_path(payload, grid)
            job = self._start("grid", self._grid_operation(grid, path))
        return job.view()

    def _manual_targets(self, payload: dict[str, Any]) -> list[ModelMetadata]:
        metadata = self._metadata()
        selected = self._selected_models({"models": payload.get("models")})
        targets = []
        for model, mode, options, _, _ in selected:
            meta = metadata[model]
            if mode != DriverMode.MANUAL or (payload.get("orbit") and not meta.orbit_supported):
                raise ApiError("仅支持已启用的手动模型")
            targets.append(layout(meta, options))
        return targets

    def manual_templates(self, payload: dict[str, Any]) -> dict[str, Any]:
        targets = self._manual_targets(payload)
        start = utc(payload["time"])
        if payload.get("orbit"):
            end = utc(payload["end"])
            if end <= start:
                raise ApiError("轨道结束 UTC 必须晚于开始时间")
            times: tuple[datetime, ...] = (start, end)
        elif _simulation_output(payload) == "global_grid":
            times = (start,)
        else:
            axis = payload["series" if payload["output"] == "time_series" else "section"]
            times = inclusive_time_axis(
                start, utc(axis["end"]), _time_step(axis["step_hours"], "时间步长无效")
            )[2]
        return self._start(
            "manual_template", lambda report, cancelled: templates(targets, times, cancelled)
        ).view()

    def preview_manual(self, payload: dict[str, Any]) -> dict[str, Any]:
        if payload.get("orbit"):
            targets = self._manual_targets(payload)
            if len(targets) != 1:
                raise ApiError("轨道逐个核对模型")
            meta = targets[0]
            document = self.manual_files.bind(payload, {meta.model_id})[meta.model_id]
            times = (utc(payload["time"]), utc(payload["end"]))
            return self._start(
                "manual_preview",
                lambda report, cancelled: document.orbit(meta, times, cancelled, preview=True),
            ).view()
        if "manual_files" not in payload and not isinstance(payload.get("manual"), dict):
            raise ApiError("请先选择驱动 JSON")
        output = _simulation_output(payload)
        if output == "time_series":
            requests: list[Any] = self._series_requests(payload)
        elif output in {"latitude_time", "longitude_time"}:
            requests = self._section_requests(payload, output)
        else:
            requests = self._grid_requests(payload)
        path = self._manual_path(payload, requests)
        if isinstance(path, dict):
            selected = [r for r in requests if r.driver_mode == DriverMode.MANUAL]

            def operation(report: Any, cancelled: Event) -> dict[str, Any]:
                return {
                    r.model: density_csv(
                        self.workspace.simulation.models, r, path[r.model], cancelled
                    )[1]
                    for r in selected
                }

            return self._start("manual_preview", operation).view()
        manual, preview = prepare_manual(self.workspace.simulation.models, requests, path)
        return {"models": sorted(manual), "preview": preview}

    def _grid_operation(self, requests: list[GridRequest], path: ManualInput) -> Any:
        workspace = self.workspace

        def operation(report: Any, cancelled: Event) -> dict[str, Any]:
            manual, _ = prepare_manual(workspace.simulation.models, requests, path, cancelled)
            task = workspace.simulation.create_task(
                requests,
                manual,
                progress=report,
                cancellation=cancelled,
            )
            report(task)
            with operation_context(report, cancelled):
                if cancelled.is_set():
                    task.cancel()
                task.run()
            fields = task.completed_fields
            records = tuple(workspace.history.details(str(field.run_id)) for field in fields)
            self.grid = GridOutcome(fields, records)
            self._remember("grid", self.grid)
            self.perturbations.clear()
            self.last_output = "grid"
            return self._grid_payload()

        return operation

    def _series_operation(self, requests: list[PointTimeSeriesRequest], path: ManualInput) -> Any:
        workspace = self.workspace

        def operation(report: Any, cancelled: Event) -> dict[str, Any]:
            manual, _ = prepare_manual(workspace.simulation.models, requests, path, cancelled)
            task = workspace.time_series.create_task(
                requests, manual, progress=report, cancellation=cancelled
            )
            report(task)
            with operation_context(report, cancelled):
                if cancelled.is_set():
                    task.cancel()
                task.run()
            fields = task.completed_fields
            records = tuple(workspace.history.details(str(field.run_id)) for field in fields)
            self.series = SeriesOutcome(SampleGroup(fields, records, task.driver_traces))
            self._remember("series", self.series)
            self.section = None
            self.perturbations.clear()
            self.last_output = "series"
            return self._series_payload()

        return operation

    def _section_operation(
        self, requests: list[SectionTimeSeriesRequest], path: ManualInput
    ) -> Any:
        workspace = self.workspace

        def operation(report: Any, cancelled: Event) -> dict[str, Any]:
            manual, _ = prepare_manual(workspace.simulation.models, requests, path, cancelled)
            task = workspace.section.create_task(
                requests, manual, progress=report, cancellation=cancelled
            )
            report(task)
            with operation_context(report, cancelled):
                if cancelled.is_set():
                    task.cancel()
                task.run()
            fields = task.completed_fields
            records = tuple(workspace.history.details(str(field.run_id)) for field in fields)
            self.section = SectionOutcome(
                SampleGroup(fields, records, task.driver_traces),
                cast(SectionAxis, requests[0].axis),
                requests[0].fixed,
                requests[0].resolution_deg,
            )
            self._remember("section", self.section)
            self.series = None
            self.perturbations.clear()
            self.last_output = "section"
            return self._section_payload()

        return operation

    # ----------------------------------------------------------------- results

    def _grid_payload(self, outcome: GridOutcome | None = None) -> dict[str, Any]:
        if outcome is None:
            outcome = self.grid
        if outcome is None:
            return {"kind": None, "fields": [], "records": [], "views": []}
        return {
            "kind": "grid",
            "workspace_id": self.workspace_id,
            "fields": [
                _field_summary(field, record)
                for field, record in zip(outcome.fields, outcome.records, strict=True)
            ],
            "records": provenance_records(outcome.records),
            "views": self._views(outcome),
            "result_id": next(
                (e.result_id for e in self.library.entries("grid") if e.outcome is outcome), None
            ),
        }

    def _time_result_id(self, kind: ResultKind, outcome: SeriesOutcome) -> str | None:
        return next((e.result_id for e in self.library.entries(kind) if e.outcome is outcome), None)

    def _series_payload(self, outcome: SeriesOutcome | None = None) -> dict[str, Any]:
        if outcome is None:
            outcome = self.series
        if outcome is None:
            return {"kind": None, "fields": [], "records": []}
        return {
            "kind": "series",
            "workspace_id": self.workspace_id,
            "result_id": self._time_result_id("series", outcome),
            "fields": [
                _field_summary(field, record)
                for field, record in zip(outcome.fields, outcome.records, strict=True)
            ],
            "records": outcome.summaries,
        }

    def _section_payload(self, outcome: SectionOutcome | None = None) -> dict[str, Any]:
        if outcome is None:
            outcome = self.section
        if outcome is None:
            return {
                "kind": None,
                "fields": [],
                "records": [],
                "axis": None,
                "fixed": None,
                "resolution_deg": None,
            }
        return {
            "kind": "section",
            "workspace_id": self.workspace_id,
            "result_id": self._time_result_id("section", outcome),
            "fields": [
                _field_summary(field, record)
                for field, record in zip(outcome.fields, outcome.records, strict=True)
            ],
            "records": outcome.summaries,
            "axis": outcome.axis,
            "fixed": outcome.fixed,
            "resolution_deg": outcome.resolution_deg,
        }

    def results(self, page: str, query: Mapping[str, str] | None = None) -> dict[str, Any]:
        if page == "comparison":
            return self._comparison_payload(query or {})
        if page == "series":
            return self._series_payload()
        if page == "section":
            return self._section_payload()
        if page == "grid":
            return self._grid_payload()
        if self.last_output == "series":
            return self._series_payload()
        if self.last_output == "section":
            return self._section_payload()
        return self._grid_payload()

    @staticmethod
    def _comparison_group_labels(
        entries: Sequence[ResultEntry], fields: Sequence[DensityField]
    ) -> list[str]:
        return [
            f"{name} · 结果组：{entry.label}"
            for name, entry in zip(model_labels(fields), entries, strict=True)
        ]

    def _comparison_payload(self, query: Mapping[str, str]) -> dict[str, Any]:
        fields, entries, selection, notes = self._comparison_selection(query)
        if not fields:
            return {
                "kind": None,
                "fields": [],
                "records": [],
                "views": [],
                "selection": selection,
                "analysis": None,
                "messages": notes,
            }
        records = [
            record_for(entry.outcome, field.run_id) or {}
            for field, entry in zip(fields, entries, strict=True)
        ]
        return {
            "kind": "grid",
            "fields": [
                _field_summary(field, record) for field, record in zip(fields, records, strict=True)
            ],
            "records": provenance_records(records),
            "views": self._comparison_views(fields),
            "selection": selection,
            "aligned": self._aligned(fields),
            "analysis": self._comparison_analysis(fields),
            "messages": [*notes, *self._comparison_group_labels(entries, fields)],
        }

    def _comparison_analysis(self, fields: Sequence[DensityField]) -> dict[str, Any] | None:
        """Per-model deviation from result B, the reference of every difference formula.

        The direction matches the difference maps: ``model − B`` with B as the
        relative denominator. Only aligned fields can be compared, including
        fields from different groups.
        """
        if len(fields) != 2:
            return None
        reference = fields[1]
        reference_name = model_name(reference)
        labels = model_labels(fields)
        aligned = self._aligned(fields)
        analysis: dict[str, Any] = {
            "reference": {
                "role": "B",
                "model_id": reference.model_id,
                "model_name": reference_name,
                "run_id": reference.run_id,
            },
            "aligned": aligned,
            "formula": {
                "absolute": "模型 − B",
                "relative": "100 × (模型 − B) / B",
            },
            "unit": DENSITY_UNIT,
            "rows": [],
            "messages": [],
        }
        if not aligned:
            analysis["messages"].append(
                f"{labels[0]} 与 {labels[1]} 的 UTC、几何高度、网格或密度单位不同，"
                "只并列展示，不计算偏差。"
            )
            return analysis
        for role, field in zip("AB", fields, strict=True):
            summary = deviation_summary(reference.density_kg_m3, field.density_kg_m3)
            analysis["rows"].append(
                {
                    "role": role,
                    "model_id": field.model_id,
                    "model_name": str(field.calculation_metadata.get("model_name", field.model_id)),
                    "run_id": field.run_id,
                    "is_reference": role == "B",
                    **summary.payload(),
                }
            )
        _label_deviations(analysis, labels)
        return analysis

    def _comparison_views(self, fields: Sequence[DensityField]) -> list[dict[str, str]]:
        if not fields:
            return []
        if len(fields) == 1:
            return [{"key": "0", "label": model_name(fields[0])}]
        views: list[dict[str, str]] = [{"key": "both", "label": "并列地图 · 统一色标"}]
        if self._aligned(fields):
            views.extend(difference_views(fields))
        return views

    @staticmethod
    def _views(outcome: GridOutcome) -> list[dict[str, str]]:
        names = [
            str(field.calculation_metadata.get("model_name", field.model_id))
            for field in outcome.fields
        ]
        views: list[dict[str, str]] = []
        aligned = False
        if len(outcome.fields) == 2:
            try:
                require_aligned(*outcome.fields)
            except ValueError:
                aligned = False
            else:
                aligned = True
        if aligned:
            views.append({"key": "both", "label": "并列地图 · 统一色标"})
        views.extend({"key": str(index), "label": name} for index, name in enumerate(names))
        return views

    def _grid_outcome(self, result_id: str) -> GridOutcome | None:
        if not result_id:
            return self.grid
        entry = self.library.get(result_id)
        if entry is None or entry.kind != "grid":
            raise ApiError("全球结果组不存在或已失效，请刷新结果列表")
        return cast(GridOutcome, entry.outcome)

    def _sample_ids(self, comparison: bool, fields: Sequence[DensityField]) -> list[str]:
        ids = [str(field.run_id) for field in fields]
        self._legacy_sample_ids[comparison] = ids
        return ids

    def map_payload(self, query: dict[str, str]) -> dict[str, Any]:
        page = query.get("page", "grid")
        comparison = page == "comparison"
        entries: tuple[ResultEntry, ...] = ()
        selection: dict[str, str] = {}
        notes: list[str] = []
        if comparison:
            fields, entries, selection, notes = self._comparison_selection(query)
            if not fields:
                raise ApiError("请先运行全球模拟，或在比较页选择保留的结果组")
            views = self._comparison_views(fields)
            view = query.get("view") or (views[0]["key"] if views else "0")
            request = self._grid_request(fields[0])
            titles, heading = self._comparison_titles(fields)
        else:
            outcome = self._grid_outcome(query.get("result_id", ""))
            if outcome is None or not outcome.fields:
                raise ApiError("运行全球模拟或从历史打开结果，暂无地图")
            fields = outcome.fields
            view = query.get("view") or self._views(outcome)[0]["key"]
            index = int(view) if view.isdigit() else 0
            if index >= len(fields):
                raise ApiError(f"未知视图 {view}")
            request = outcome.request(index)
            titles, heading = None, None
        scale = cast(Scale, query.get("scale", "log10"))
        requested_projection = query.get("projection", "plate_carree")
        if requested_projection not in ("plate_carree", "robinson"):
            # 球面由前端画布渲染，二维地图接口只接受平面投影。
            raise ApiError("二维地图只支持 Plate Carrée 或 Robinson 投影")
        projection = cast(Projection, requested_projection)
        limits = self._limits(query)
        from thermodensity.web.render import map_view

        try:
            payload = map_view(
                request,
                fields,
                view=view,
                scale=scale,
                projection=projection,
                limits=limits,
                page=page,
                titles=titles,
                heading=heading,
            )
        except ValueError as error:
            if comparison and view.startswith("diff:"):
                raise ApiError(
                    f"无法计算差值：{error}。请选择 UTC 时刻与几何高度都相同的结果。"
                ) from error
            raise
        if comparison:
            payload["selection"] = selection
            payload["diagnostics"].extend(notes)
            payload["diagnostics"].extend(self._comparison_group_labels(entries, fields))
        shown = fields if view == "both" or view.startswith("diff:") else (fields[int(view)],)
        payload["sample_run_ids"] = self._sample_ids(comparison, shown)
        return payload

    def _cached_globe(self, key: tuple[Any, ...], factory: Any) -> dict[str, Any]:
        payload = self._globe_cache.get(key)
        if payload is None:
            payload = cast(dict[str, Any], factory())
            self._globe_cache[key] = payload
            while len(self._globe_cache) > 8:
                self._globe_cache.pop(next(iter(self._globe_cache)))
        return payload

    def globe_payload(self, query: dict[str, str]) -> dict[str, Any]:
        """Texture(s) for one or two interactive globes, sharing scale and limits."""
        from thermodensity.web.render import globe_compare_view, globe_difference_view, globe_view

        page = query.get("page", "grid")
        comparison = page == "comparison"
        selection: dict[str, str] = {}
        if comparison:
            fields, entries, selection, _notes = self._comparison_selection(query)
            if not fields:
                raise ApiError("请先运行全球模拟，或在比较页选择保留的结果组")
            views = self._comparison_views(fields)
            requested = query.get("view") or (views[0]["key"] if views else "0")
            request = self._grid_request(fields[0])
        else:
            outcome = self._grid_outcome(query.get("result_id", ""))
            if outcome is None or not outcome.fields:
                raise ApiError("运行全球模拟或从历史打开结果，暂无球面视图")
            fields = outcome.fields
            entries = ()
            request = outcome.request(0)
            requested = query.get("view") or self._views(outcome)[0]["key"]
        scale = query.get("scale", "log10")
        if scale not in ("log10", "linear"):
            raise ApiError("球面只支持 log10 或线性密度色标")
        limits = self._limits(query)
        ids = tuple(field.run_id for field in fields)
        cacheable = bool(ids) and all(item is not None for item in ids)
        shown: tuple[DensityField, ...]

        if requested.startswith("diff:"):
            if len(fields) != 2:
                raise ApiError("差值球面需要两个结果")
            name = requested.removeprefix("diff:")
            if name not in DIFFERENCE_KEYS:
                raise ApiError(f"未知差值类型 {name}")
            try:
                differences = compare_fields(fields[0], fields[1])
            except ValueError as error:
                raise ApiError(
                    f"无法计算球面差值：{error}。请选择 UTC 时刻与几何高度都相同的结果。"
                ) from error
            difference = differences[DIFFERENCE_KEYS.index(name)]
            shown = fields
            request = self._grid_request(fields[0])
            key: tuple[Any, ...] = ("difference", name, ids, limits)
            payload = (
                self._cached_globe(key, lambda: globe_difference_view(request, difference, shown))
                if cacheable
                else globe_difference_view(request, difference, shown)
            )
        elif requested == "both":
            if len(fields) < 2:
                raise ApiError("并列球面需要两个结果")
            shown = tuple(fields[:2])
            key = ("density", "both", ids[:2], scale, limits)
            payload = (
                self._cached_globe(
                    key,
                    lambda: globe_compare_view(
                        request, shown, scale=cast(Scale, scale), limits=limits
                    ),
                )
                if cacheable
                else globe_compare_view(request, shown, scale=cast(Scale, scale), limits=limits)
            )
        else:
            if not requested.isdigit() or int(requested) >= len(fields):
                raise ApiError(f"未知球面视图 {requested}")
            index = int(requested)
            field = fields[index]
            shown = (field,)
            request = self._grid_request(field)
            key = ("density", index, field.run_id, scale, limits)
            payload = (
                self._cached_globe(
                    key, lambda: globe_view(request, field, scale=cast(Scale, scale), limits=limits)
                )
                if cacheable
                else globe_view(request, field, scale=cast(Scale, scale), limits=limits)
            )
        result = dict(payload)
        result["sample_run_ids"] = self._sample_ids(comparison, shown)
        if comparison:
            result["selection"] = selection
            result["groups"] = [entry.payload() for entry in entries]
            if len(shown) == 2 and not self._same_time_altitude(*shown):
                result["captions"], _ = self._comparison_titles(shown)
        return result

    @staticmethod
    def _limits(query: dict[str, str]) -> ColorLimits | None:
        lower, upper = query.get("min", "").strip(), query.get("max", "").strip()
        if not lower and not upper:
            return None
        try:
            return validate_color_limits((float(lower), float(upper)))
        except (TypeError, ValueError) as error:
            raise ApiError("手动色标需填写有限上下限，且下限小于上限") from error

    def series_payload(self, query: dict[str, str]) -> dict[str, Any]:
        from thermodensity.visualization.density_time_series import TimeSeriesScale
        from thermodensity.web.render import (
            series_compare_view,
            series_difference_view,
            series_view,
        )

        scale = cast(TimeSeriesScale, query.get("scale", "log"))
        if scale not in ("log", "linear"):
            raise ApiError("时间序列只支持对数或线性纵轴")
        quantity = str(query.get("quantity") or DENSITY_QUANTITY)
        if quantity not in (DENSITY_QUANTITY, PERTURBATION_QUANTITY):
            raise ApiError("未知比较量；时序比较只提供密度或扰动值")
        requested = [part.strip() for part in str(query.get("results", "")).split(",")]
        ids = [item for item in requested if item]
        if ids:
            if len(ids) > MAX_SERIES_GROUPS:
                raise ApiError(f"时间序列比较最多选择 {MAX_SERIES_GROUPS} 组结果")
            try:
                entries = self.library.select("series", ids)
            except ValueError as error:
                raise ApiError(str(error)) from error
            field_a, field_b = self._result_refs(entries, query)
            view = str(query.get("view") or SERIES_OVERLAY_VIEW)
            if quantity == PERTURBATION_QUANTITY:
                payload = self._series_perturbation_payload(entries, field_a, field_b, view=view)
                view = str(payload["view"])
            elif view.startswith(DIFFERENCE_VIEW_PREFIX):
                problem = self._series_pair_problem(field_a, field_b)
                if problem is not None:
                    raise ApiError(problem)
                assert field_a is not None and field_b is not None
                try:
                    payload = series_difference_view(
                        (field_a,),
                        (field_b,),
                        key=view.removeprefix(DIFFERENCE_VIEW_PREFIX),
                        label_a=self._pair_label(entries, field_a),
                        label_b=self._pair_label(entries, field_b),
                        single_pair=True,
                    )
                except ValueError as error:
                    raise ApiError(f"时序差值无法计算：{error}") from error
            else:
                items: list[tuple[str, DensityField]] = []
                for entry in entries:
                    for field in entry.fields:
                        if len(items) >= MAX_SERIES_CURVES:
                            raise ApiError(f"时间序列比较最多绘制 {MAX_SERIES_CURVES} 条曲线")
                        items.append((entry.short_label, field))
                pair = (field_a, field_b) if field_a is not None and field_b is not None else None
                payload = series_compare_view(items, scale=scale, pair=pair)
                view = SERIES_OVERLAY_VIEW
            payload["selection"] = {
                "results": list(ids),
                "a": self._field_ref(entries, field_a),
                "b": self._field_ref(entries, field_b),
                "quantity": quantity,
            }
            payload["view"] = view
            payload["views"] = self._series_views(field_a, field_b, quantity)
            payload["quantities"] = self._series_quantities(entries, field_a, field_b)
            payload["analysis"] = self._series_analysis(entries, field_a, field_b, quantity)
            return payload
        outcome = (
            self._selection_entry(query, kinds=("series",)).outcome
            if {"workspace_id", "result_id", "run_ids"}.intersection(query)
            else self.series
        )
        if outcome is None or not outcome.fields:
            raise ApiError("暂无时间序列结果")
        return series_view(outcome.fields, scale=scale)

    @staticmethod
    def _entry_of(entries: Sequence[ResultEntry], field: DensityField) -> ResultEntry | None:
        return next(
            (entry for entry in entries if any(item is field for item in entry.fields)), None
        )

    def _field_ref(self, entries: Sequence[ResultEntry], field: DensityField | None) -> str:
        if field is None:
            return ""
        entry = self._entry_of(entries, field)
        return self._result_ref(entry, field) if entry is not None else ""

    def _pair_label(self, entries: Sequence[ResultEntry], field: DensityField) -> str:
        """诊断行用的 A/B 标签：模型名加重结果组的中文短标签。"""
        name = str(field.calculation_metadata.get("model_name", field.model_id))
        entry = self._entry_of(entries, field)
        return f"{name}（{entry.short_label}）" if entry is not None else name

    @staticmethod
    def _default_pair(
        entries: Sequence[ResultEntry],
    ) -> tuple[DensityField | None, DensityField | None]:
        """Prefer the same model across two groups, then two models in one group."""
        if not entries or not entries[0].fields:
            return None, None
        first = entries[0]
        if len(entries) > 1:
            matching = entries[1].field(first.fields[0].model_id)
            if matching is not None:
                return first.fields[0], matching
        if len(first.fields) > 1:
            return first.fields[0], first.fields[1]
        if len(entries) > 1 and entries[1].fields:
            return first.fields[0], entries[1].fields[0]
        return first.fields[0], None

    def _result_refs(
        self, entries: Sequence[ResultEntry], query: Mapping[str, str]
    ) -> tuple[DensityField | None, DensityField | None]:
        """Resolve the explicit A/B picks, defaulting to a useful pair."""
        selected = {entry.result_id for entry in entries}
        a_ref = str(query.get("a") or "").strip()
        b_ref = str(query.get("b") or "").strip()
        if b_ref and not a_ref:
            raise ApiError("请先选择 A 模型，再选择 B 模型")

        def resolve(ref: str, label: str) -> DensityField | None:
            if not ref:
                return None
            entry, field = self._parse_result_ref(ref)
            if entry.result_id not in selected:
                raise ApiError(f"所选 {label} 不在已选择的结果组中")
            return field

        field_a = resolve(a_ref, "A 模型")
        field_b = resolve(b_ref, "B 模型")
        if field_a is None and field_b is None:
            return self._default_pair(entries)
        if field_b is None:
            candidates = [
                field
                for entry in entries
                for field in entry.fields
                if field_a is None or field is not field_a
            ]
            field_b = candidates[0] if candidates else None
        return field_a, field_b

    @staticmethod
    def _series_pair_problem(
        field_a: DensityField | None, field_b: DensityField | None
    ) -> str | None:
        if field_a is None or field_b is None:
            return (
                "时序差值需要 A、B 两个模型；未指定模型时要求恰好选择两组结果，"
                "或同一结果组内含两个模型"
            )
        try:
            require_aligned(field_a, field_b)
        except ValueError as error:
            return f"时序差值要求两个模型使用同一 UTC 轴、同一位置与高度：{error}"
        return None

    def _series_difference_problem(
        self,
        field_a: DensityField | None,
        field_b: DensityField | None,
        quantity: str,
    ) -> str | None:
        problem = self._series_pair_problem(field_a, field_b)
        if problem is not None:
            return problem
        if quantity == PERTURBATION_QUANTITY:
            return self._perturbation_pair_problem(field_a, field_b, "series")
        return None

    def _series_views(
        self,
        field_a: DensityField | None,
        field_b: DensityField | None,
        quantity: str,
    ) -> list[dict[str, str]]:
        views = [{"key": SERIES_OVERLAY_VIEW, "label": "叠加曲线 · 各保留原始采样"}]
        if self._series_difference_problem(field_a, field_b, quantity) is None:
            assert field_a is not None and field_b is not None
            views.extend(
                difference_views((field_a, field_b), perturbation=quantity == PERTURBATION_QUANTITY)
            )
        return views

    def _series_quantities(
        self,
        entries: Sequence[ResultEntry],
        field_a: DensityField | None,
        field_b: DensityField | None,
    ) -> list[dict[str, Any]]:
        candidates = (
            [field_a, field_b]
            if field_a is not None and field_b is not None
            else [field for entry in entries for field in entry.fields]
        )
        available = any(
            self._perturbation_record_for(field, "series")[0] is not None
            for field in candidates
            if field is not None
        )
        return [
            {"key": DENSITY_QUANTITY, "label": "密度 ρ", "available": True},
            {"key": PERTURBATION_QUANTITY, "label": "扰动值 Δρ", "available": available},
        ]

    def _series_analysis(
        self,
        entries: Sequence[ResultEntry],
        field_a: DensityField | None,
        field_b: DensityField | None,
        quantity: str,
    ) -> dict[str, Any] | None:
        """Paired deviations for the explicit A/B models, on ρ or on saved Δρ."""
        if quantity == PERTURBATION_QUANTITY:
            perturbations = self._perturbation_pair(entries, field_a, field_b, "series")
            if perturbations is None:
                return None
            return self._pair_analysis(
                entries,
                field_a,
                field_b,
                noun="采样点",
                fallback="只提供叠加曲线",
                quantity=quantity,
                perturbations=perturbations,
            )
        return self._pair_analysis(
            entries, field_a, field_b, noun="采样点", fallback="只提供叠加曲线"
        )

    def _section_analysis(
        self,
        entries: Sequence[ResultEntry],
        field_a: DensityField | None,
        field_b: DensityField | None,
        quantity: str = DENSITY_QUANTITY,
    ) -> dict[str, Any] | None:
        """剖面 A/B 的偏差统计：参照、公式、掩膜与时序、网格一致（可作用于 Δρ）。"""
        perturbations = None
        if quantity == PERTURBATION_QUANTITY:
            perturbations = self._perturbation_pair(entries, field_a, field_b, "section")
            if perturbations is None:
                return None
        return self._pair_analysis(
            entries,
            field_a,
            field_b,
            noun="剖面格点",
            fallback="只提供并列分面",
            quantity=quantity,
            perturbations=perturbations,
        )

    def _pair_analysis(
        self,
        entries: Sequence[ResultEntry],
        field_a: DensityField | None,
        field_b: DensityField | None,
        *,
        noun: str,
        fallback: str,
        quantity: str = DENSITY_QUANTITY,
        perturbations: tuple[FloatArray, FloatArray] | None = None,
    ) -> dict[str, Any] | None:
        """Two rows of deviations for one explicit A/B pair.

        参照固定为 B，与差值公式 ``A − B`` 及相对差分母一致；时序与剖面共用同一
        结构，密度与扰动值共用同一张表，只有计数单位（采样点 / 剖面格点）、
        被比较的数组（ρ 或 Δρ）与公式措辞不同。扰动值的相对偏差以 ``|Δρ_B|``
        为分母、对数比取幅度比，见 :func:`compare_perturbations`。
        """
        if field_a is None or field_b is None:
            return None
        if quantity == PERTURBATION_QUANTITY and perturbations is None:
            return None
        entry_a = self._entry_of(entries, field_a)
        entry_b = self._entry_of(entries, field_b)
        name_a, name_b = model_name(field_a), model_name(field_b)
        labels = model_labels((field_a, field_b))
        formulas = (
            {"absolute": "Δρ_A − Δρ_B", "relative": "100 × (Δρ_A − Δρ_B) / |Δρ_B|"}
            if quantity == PERTURBATION_QUANTITY
            else {"absolute": "A − B", "relative": "100 × (A − B) / B"}
        )
        analysis: dict[str, Any] = {
            "reference": {
                "role": "B",
                "model_id": field_b.model_id,
                "model_name": name_b,
                "run_id": field_b.run_id,
                "result_id": entry_b.result_id if entry_b is not None else None,
            },
            "quantity": quantity,
            "aligned": True,
            "formula": formulas,
            "unit": DENSITY_UNIT,
            "rows": [],
            "messages": [],
        }
        try:
            require_aligned(field_a, field_b)
        except ValueError:
            analysis["aligned"] = False
            analysis["messages"].append(
                f"{labels[0]} 与 {labels[1]} 的 UTC 轴、位置、高度或密度单位不同，"
                f"{fallback}，不计算偏差。"
            )
            return analysis
        if quantity == PERTURBATION_QUANTITY:
            assert perturbations is not None
            values_a, values_b = perturbations
            summary = perturbation_summary(values_b, values_a)
            reference_summary = perturbation_summary(values_b, values_b)
        else:
            summary = deviation_summary(field_b.density_kg_m3, field_a.density_kg_m3)
            reference_summary = deviation_summary(field_b.density_kg_m3, field_b.density_kg_m3)
        analysis["rows"] = [
            {
                "role": "A",
                "model_id": field_a.model_id,
                "model_name": name_a,
                "run_id": field_a.run_id,
                "result_id": entry_a.result_id if entry_a is not None else None,
                "is_reference": False,
                **summary.payload(),
            },
            {
                "role": "B",
                "model_id": field_b.model_id,
                "model_name": name_b,
                "run_id": field_b.run_id,
                "result_id": entry_b.result_id if entry_b is not None else None,
                "is_reference": True,
                **reference_summary.payload(),
            },
        ]
        _label_deviations(analysis, labels, noun=noun)
        return analysis

    def _perturbation_items(
        self,
        entries: Sequence[ResultEntry],
        field_a: DensityField | None,
        field_b: DensityField | None,
        kind: PerturbationKind,
        *,
        noun: str,
    ) -> tuple[list[tuple[str, DensityField, FloatArray]], list[str], list[str]]:
        """Saved Δρ for the A/B pair, or for every selected model when one side is missing.

        Returns the drawable items, the per-model notes (reference run and constants)
        and the models that were skipped with the reason, so both the overlay/panels
        view and the difference view describe the same set of records.
        """
        candidates = (
            [field_a, field_b]
            if field_a is not None and field_b is not None
            else [field for entry in entries for field in entry.fields]
        )
        items: list[tuple[str, DensityField, FloatArray]] = []
        notes: list[str] = []
        missing: list[str] = []
        for field in candidates:
            if field is None:
                continue
            name = str(field.calculation_metadata.get("model_name", field.model_id))
            meta = self._section_meta(entries, field) if kind == "section" else {}
            record, problem = self._perturbation_record_for(field, kind, **meta)
            if record is None:
                missing.append(f"{name}（{problem}）" if problem else name)
                continue
            if record.delta.ndim != (1 if kind == "series" else 2):
                missing.append(f"{name}（已保存的扰动值形状不是{noun}）")
                continue
            if record.delta.shape != field.request.shape:
                missing.append(f"{name}（已保存的扰动值形状与当前结果不一致）")
                continue
            entry = self._entry_of(entries, field)
            notes.append(
                f"{name} · 参考运行 {record.reference_run_id or '未登记'} · "
                f"常量驱动 {_constant_text(record.inputs)}"
            )
            items.append((entry.short_label if entry is not None else "", field, record.delta))
        return items, notes, missing

    @staticmethod
    def _delta_of(
        items: Sequence[tuple[str, DensityField, FloatArray]], field: DensityField
    ) -> FloatArray | None:
        return next((delta for _label, item, delta in items if item is field), None)

    def _perturbation_pair(
        self,
        entries: Sequence[ResultEntry],
        field_a: DensityField | None,
        field_b: DensityField | None,
        kind: PerturbationKind,
    ) -> tuple[FloatArray, FloatArray] | None:
        """Both saved Δρ arrays, or ``None`` when either side has no record."""
        if field_a is None or field_b is None:
            return None
        items, _notes, _missing = self._perturbation_items(
            entries, field_a, field_b, kind, noun="定点时间序列" if kind == "series" else "时变剖面"
        )
        delta_a = self._delta_of(items, field_a)
        delta_b = self._delta_of(items, field_b)
        if delta_a is None or delta_b is None:
            return None
        return delta_a, delta_b

    def _perturbation_pair_problem(
        self,
        field_a: DensityField | None,
        field_b: DensityField | None,
        kind: PerturbationKind,
        *,
        entries: Sequence[ResultEntry] | None = None,
    ) -> str | None:
        """Why Δρ cannot be differenced, or ``None`` when both sides have a record."""
        if field_a is None or field_b is None:
            return "扰动值差值需要 A、B 两个模型"
        missing: list[str] = []
        for field in (field_a, field_b):
            name = str(field.calculation_metadata.get("model_name", field.model_id))
            meta = self._section_meta(entries, field) if kind == "section" and entries else {}
            record, _problem = self._perturbation_record_for(field, kind, **meta)
            if record is None:
                missing.append(name)
        if missing:
            return f"扰动值差值需要 A、B 都有已保存的 Δρ；缺少：{'、'.join(missing)}"
        return None

    def _series_perturbation_payload(
        self,
        entries: Sequence[ResultEntry],
        field_a: DensityField | None,
        field_b: DensityField | None,
        *,
        view: str,
    ) -> dict[str, Any]:
        """Overlay saved Δρ curves or draw the chosen difference of the A/B pair."""
        from thermodensity.web.render import (
            series_perturbation_difference_view,
            series_perturbation_view,
        )

        items, notes, missing = self._perturbation_items(
            entries, field_a, field_b, "series", noun="定点时间序列"
        )
        if view.startswith(DIFFERENCE_VIEW_PREFIX):
            problem = self._series_difference_problem(field_a, field_b, PERTURBATION_QUANTITY)
            if problem is not None:
                raise ApiError(problem)
            assert field_a is not None and field_b is not None
            key = view.removeprefix(DIFFERENCE_VIEW_PREFIX)
            if key not in DIFFERENCE_KEYS:
                raise ApiError(f"未知差值类型 {key}")
            delta_a = self._delta_of(items, field_a)
            delta_b = self._delta_of(items, field_b)
            assert delta_a is not None and delta_b is not None
            difference = compare_perturbations(delta_a, delta_b)[DIFFERENCE_KEYS.index(key)]
            try:
                payload = series_perturbation_difference_view(
                    field_a,
                    field_b,
                    difference,
                    key=key,
                    label_a=self._pair_label(entries, field_a),
                    label_b=self._pair_label(entries, field_b),
                )
            except ValueError as error:
                raise ApiError(f"扰动值差值无法绘制：{error}") from error
            payload["quantity"] = PERTURBATION_QUANTITY
            return payload
        if not items:
            problems = f"：{'；'.join(missing)}" if missing else ""
            raise ApiError("所选结果没有已保存的扰动值；请先在密度模拟页计算扰动值" + problems)
        if missing:
            notes.append(f"以下模型没有可用的扰动值，未绘制：{'、'.join(missing)}")
        payload = series_perturbation_view(items, notes=notes)
        payload["quantity"] = PERTURBATION_QUANTITY
        return payload

    def section_payload(self, query: dict[str, str]) -> dict[str, Any]:
        from thermodensity.visualization.density_section import SectionScale
        from thermodensity.web.render import section_difference_view, section_view

        scale = cast(SectionScale, query.get("scale", "log10"))
        if scale not in ("log10", "linear"):
            raise ApiError("时变剖面只支持 log10 或线性密度色标")
        quantity = str(query.get("quantity") or DENSITY_QUANTITY)
        if quantity not in (DENSITY_QUANTITY, PERTURBATION_QUANTITY):
            raise ApiError("未知比较量；剖面比较只提供密度或扰动值")
        requested = [part.strip() for part in str(query.get("results", "")).split(",")]
        ids = [item for item in requested if item]
        if ids:
            if len(ids) > MAX_COMPARISON_GROUPS:
                raise ApiError(f"剖面比较最多选择 {MAX_COMPARISON_GROUPS} 组结果")
            try:
                entries = self.library.select("section", ids)
            except ValueError as error:
                raise ApiError(str(error)) from error
            axis = cast(SectionAxis, entries[0].outcome.axis)
            if any(entry.outcome.axis != axis for entry in entries):
                raise ApiError("剖面比较要求相同的剖面方向（固定经度或固定纬度）")
            field_a, field_b = self._result_refs(entries, query)
            view = str(query.get("view") or SECTION_PANELS_VIEW)
            if quantity == PERTURBATION_QUANTITY:
                payload = self._section_perturbation_payload(
                    entries, field_a, field_b, axis=axis, view=view
                )
                view = str(payload["view"])
            elif view.startswith(DIFFERENCE_VIEW_PREFIX):
                problem = self._section_pair_problem(entries, field_a, field_b)
                if problem is not None:
                    raise ApiError(problem)
                assert field_a is not None and field_b is not None
                try:
                    payload = section_difference_view(
                        (field_a,),
                        (field_b,),
                        key=view.removeprefix(DIFFERENCE_VIEW_PREFIX),
                        axis=axis,
                        label_a=self._pair_label(entries, field_a),
                        label_b=self._pair_label(entries, field_b),
                        single_pair=True,
                    )
                except ValueError as error:
                    raise ApiError(f"剖面差值无法计算：{error}") from error
            else:
                if len(entries) == 1:
                    fields = entries[0].fields
                    titles = None
                else:
                    # Keep one panel per group. When the pair spans both groups,
                    # take the actual selected fields in comparison order.
                    assert field_a is not None and field_b is not None
                    entry_a = self._entry_of(entries, field_a)
                    entry_b = self._entry_of(entries, field_b)
                    panel_entries: Sequence[ResultEntry]
                    if entry_a is not None and entry_b is not None and entry_a is not entry_b:
                        fields = (field_a, field_b)
                        panel_entries = (entry_a, entry_b)
                        names = model_labels(fields)
                    else:
                        panel_entries = entries
                        fields = tuple(entry.fields[0] for entry in panel_entries)
                        names = [model_name(field) for field in fields]
                    titles = [
                        f"{name}\n{entry.figure_label}"
                        for name, entry in zip(names, panel_entries, strict=True)
                    ]
                try:
                    payload = section_view(
                        fields,
                        axis=axis,
                        scale=scale,
                        titles=titles,
                    )
                except ValueError as error:
                    raise ApiError(f"剖面无法比较：{error}") from error
                view = SECTION_PANELS_VIEW
            payload["selection"] = {
                "results": list(ids),
                "a": self._field_ref(entries, field_a),
                "b": self._field_ref(entries, field_b),
                "quantity": quantity,
            }
            payload["view"] = view
            payload["views"] = self._section_views(entries, field_a, field_b, quantity)
            payload["quantities"] = self._section_quantities(entries, field_a, field_b)
            payload["analysis"] = self._section_analysis(entries, field_a, field_b, quantity)
            return payload
        outcome = (
            self._selection_entry(query, kinds=("section",)).outcome
            if {"workspace_id", "result_id", "run_ids"}.intersection(query)
            else self.section
        )
        if outcome is None or not outcome.fields:
            raise ApiError("暂无时变剖面结果")
        return section_view(
            outcome.fields,
            axis=outcome.axis,
            scale=scale,
        )

    def _section_pair_problem(
        self,
        entries: Sequence[ResultEntry],
        field_a: DensityField | None,
        field_b: DensityField | None,
        *,
        label: str = "剖面差值",
    ) -> str | None:
        """Why the picked A/B sections cannot be drawn together, or ``None``.

        与时序同一判定顺序：先要有 A、B 两个模型，再要求同一剖面方向、同一条
        剖面线、同一分辨率与同一 UTC 轴。断面元数据来自结果组，逐点一致性由
        ``require_aligned()`` 承担，因此提示能指出是哪一项不一致。``label``
        只换提示的主语：扰动值同样要求两条剖面共用一个画布与色标。
        """
        if field_a is None or field_b is None:
            return (
                f"{label}需要 A、B 两个模型；未指定时要求恰好选择两组结果，或同一结果组内含两个模型"
            )
        entry_a = self._entry_of(entries, field_a)
        entry_b = self._entry_of(entries, field_b)
        if entry_a is not None and entry_b is not None:
            if entry_a.outcome.axis != entry_b.outcome.axis:
                return f"{label}要求相同的剖面方向（固定经度或固定纬度）"
            if float(entry_a.outcome.fixed) != float(entry_b.outcome.fixed):
                return f"{label}要求相同的固定坐标"
            if int(entry_a.outcome.resolution_deg) != int(entry_b.outcome.resolution_deg):
                return f"{label}要求相同的剖面格点分辨率"
        try:
            require_aligned(field_a, field_b)
        except ValueError as error:
            return f"{label}要求同一 UTC 轴、同一条剖面线与同一高度：{error}"
        return None

    def _section_difference_problem(
        self,
        entries: Sequence[ResultEntry],
        field_a: DensityField | None,
        field_b: DensityField | None,
        quantity: str,
    ) -> str | None:
        label = "剖面差值" if quantity == DENSITY_QUANTITY else "扰动值比较"
        problem = self._section_pair_problem(entries, field_a, field_b, label=label)
        if problem is not None:
            return problem
        if quantity == PERTURBATION_QUANTITY:
            return self._perturbation_pair_problem(field_a, field_b, "section", entries=entries)
        return None

    def _section_views(
        self,
        entries: Sequence[ResultEntry],
        field_a: DensityField | None,
        field_b: DensityField | None,
        quantity: str,
    ) -> list[dict[str, str]]:
        views = [{"key": SECTION_PANELS_VIEW, "label": "并列分面 · 统一色标"}]
        if self._section_difference_problem(entries, field_a, field_b, quantity) is None:
            assert field_a is not None and field_b is not None
            views.extend(
                difference_views((field_a, field_b), perturbation=quantity == PERTURBATION_QUANTITY)
            )
        return views

    def _section_quantities(
        self,
        entries: Sequence[ResultEntry],
        field_a: DensityField | None,
        field_b: DensityField | None,
    ) -> list[dict[str, Any]]:
        """与 ``_series_quantities`` 同构：扰动值只在已保存时可选。"""
        candidates = (
            [field_a, field_b]
            if field_a is not None and field_b is not None
            else [field for entry in entries for field in entry.fields]
        )
        available = any(
            self._perturbation_record_for(field, "section", **self._section_meta(entries, field))[0]
            is not None
            for field in candidates
            if field is not None
        )
        return [
            {"key": DENSITY_QUANTITY, "label": "密度 ρ", "available": True},
            {"key": PERTURBATION_QUANTITY, "label": "扰动值 Δρ", "available": available},
        ]

    def _section_meta(self, entries: Sequence[ResultEntry], field: DensityField) -> dict[str, Any]:
        """剖面指纹用的方向、固定坐标与分辨率；缺失时不填，交给存储报为不一致。"""
        entry = self._entry_of(entries, field)
        if entry is None:
            return {}
        outcome = entry.outcome
        return {
            "axis": outcome.axis,
            "fixed": outcome.fixed,
            "resolution_deg": outcome.resolution_deg,
        }

    def _section_perturbation_payload(
        self,
        entries: Sequence[ResultEntry],
        field_a: DensityField | None,
        field_b: DensityField | None,
        *,
        axis: SectionAxis,
        view: str,
    ) -> dict[str, Any]:
        """Saved Δρ sections side by side, or the chosen difference of the A/B pair.

        与 ``_series_perturbation_payload`` 同一取舍：只画已保存的 Δρ，不补零；
        并列分面共用对称色标，因此 A/B 必须落在同一 UTC 轴、同一条剖面线与同一
        高度，否则色标会掩盖两组之间的坐标差异；差值视图在此之上还要求两侧都有
        记录，取差对象是 Δρ 而不是密度。
        """
        from thermodensity.web.render import (
            section_perturbation_difference_view,
            section_perturbation_view,
        )

        items, notes, missing = self._perturbation_items(
            entries, field_a, field_b, "section", noun="时变剖面"
        )
        if view.startswith(DIFFERENCE_VIEW_PREFIX):
            problem = self._section_difference_problem(
                entries, field_a, field_b, PERTURBATION_QUANTITY
            )
            if problem is not None:
                raise ApiError(problem)
            assert field_a is not None and field_b is not None
            key = view.removeprefix(DIFFERENCE_VIEW_PREFIX)
            if key not in DIFFERENCE_KEYS:
                raise ApiError(f"未知差值类型 {key}")
            delta_a = self._delta_of(items, field_a)
            delta_b = self._delta_of(items, field_b)
            assert delta_a is not None and delta_b is not None
            difference = compare_perturbations(delta_a, delta_b)[DIFFERENCE_KEYS.index(key)]
            try:
                payload = section_perturbation_difference_view(
                    field_a,
                    field_b,
                    difference,
                    key=key,
                    axis=axis,
                    label_a=self._pair_label(entries, field_a),
                    label_b=self._pair_label(entries, field_b),
                )
            except ValueError as error:
                raise ApiError(f"扰动值差值无法绘制：{error}") from error
            payload["quantity"] = PERTURBATION_QUANTITY
            return payload
        if len(items) > 1:
            problem = self._section_pair_problem(
                entries, items[0][1], items[1][1], label="扰动值比较"
            )
            if problem is not None:
                raise ApiError(problem)
        if not items:
            problems = f"：{'；'.join(missing)}" if missing else ""
            raise ApiError("所选结果没有已保存的扰动值；请先在密度模拟页计算扰动值" + problems)
        if missing:
            notes.append(f"以下模型没有可用的扰动值，未绘制：{'、'.join(missing)}")
        try:
            payload = section_perturbation_view(items, axis=axis, notes=notes)
        except ValueError as error:
            raise ApiError(f"扰动值剖面无法绘制：{error}") from error
        payload["quantity"] = PERTURBATION_QUANTITY
        return payload

    # ------------------------------------------------------------ perturbation

    def _selection_entry(
        self,
        selection: Mapping[str, Any],
        *,
        kinds: tuple[ResultKind, ...] = ("series", "section"),
        writing: bool = False,
    ) -> ResultEntry:
        """Resolve the page's retained source without activating it for other clients."""
        with self._lock:
            if selection.get("workspace_id") != self.workspace_id:
                raise ApiError("工作区已变更或未指定，请刷新页面并重新选择结果组", 409)
            result_id = selection.get("result_id")
            if not isinstance(result_id, str) or not result_id:
                raise ApiError("请指定当前显示的结果组")
            entry = self.library.get(result_id)
            if entry is None or entry.kind not in kinds:
                raise ApiError("所选结果组已失效，请重新选择", 409)
            if not writing and selection.get("run_ids") != ",".join(entry.run_ids):
                raise ApiError("结果组与源运行不匹配，请重新选择", 409)
            return entry

    @staticmethod
    def _traces(outcome: SeriesOutcome, model_id: str) -> tuple[DriverTrace, ...]:
        return tuple(trace for trace in outcome.drivers if trace.model == model_id)

    def perturbation_inputs(self, query: Mapping[str, str]) -> dict[str, Any]:
        """Driver curves as used and the default quiet constants per model."""
        with self._lock:
            entry: ResultEntry | None
            if query:
                entry = self._selection_entry(query)
            else:
                # Backwards-compatible read only. Writes never use the active group.
                entry = next(
                    (
                        e
                        for e in self.library.entries(cast(ResultKind, self.last_output))
                        if e.outcome is getattr(self, self.last_output)
                    ),
                    None,
                )
                if entry is None or entry.kind not in ("series", "section"):
                    raise ApiError("扰动值需要当前显示的定点时间序列或时变剖面结果")
            return self._perturbation_inputs(entry)

    def _perturbation_inputs(self, entry: ResultEntry) -> dict[str, Any]:
        outcome = cast(SeriesOutcome, entry.outcome)
        kind = cast(PerturbationKind, entry.kind)
        metadata = self._metadata()
        models = []
        truncated = False
        for field in outcome.fields:
            meta = metadata[field.model_id]
            traces = self._traces(outcome, field.model_id)
            inputs = reference_inputs(field, traces, meta)
            curves = [curve_payload(trace) for trace in traces]
            truncated = truncated or any(bool(curve["truncated"]) for curve in curves)
            models.append(
                {
                    "model_id": field.model_id,
                    "model_name": str(field.calculation_metadata.get("model_name", field.model_id)),
                    "driver_mode": str(field.request.driver_mode),
                    "run_id": field.run_id,
                    "reference": [asdict(item) for item in inputs],
                    "curves": curves,
                }
            )
        reference = outcome.fields[0]
        times = np.asarray(reference.request.time_utc).reshape(reference.request.shape[0], -1)[:, 0]
        stored = any(
            self._perturbation_key(field) in self.perturbations
            or self.perturbation_store.exists(field, kind)
            for field in outcome.fields
        )
        return {
            "kind": kind,
            "workspace_id": self.workspace_id,
            "result_id": entry.result_id,
            "window": {
                "start": _utc_text(cast(datetime, times[0])),
                "end": _utc_text(cast(datetime, times[-1])),
                "samples": int(times.size),
            },
            "models": models,
            "truncated": truncated,
            "result": self._perturbation_payload(entry) if stored else None,
        }

    def start_perturbation(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Recompute one model with constant drivers and keep Δρ for comparison."""
        # Keep validation and job registration atomic against root switches
        # and deletion. The job then owns this entry until it completes.
        with self._lock:
            self.ensure_idle()
            entry = self._selection_entry(payload, writing=True)
            return self._start_reference(entry, payload)

    def _start_reference(self, entry: ResultEntry, payload: dict[str, Any]) -> dict[str, Any]:
        outcome = cast(SeriesOutcome, entry.outcome)
        kind = cast(PerturbationKind, entry.kind)
        model_id = str(payload.get("model", ""))
        field = next((item for item in outcome.fields if item.model_id == model_id), None)
        if field is None:
            raise ApiError("当前结果不包含该模型")
        if not field.run_id or payload.get("run_id") != field.run_id:
            raise ApiError("所选模型与源运行不匹配，请重新选择结果组", 409)
        values = payload.get("reference")
        if not isinstance(values, dict):
            raise ApiError("缺少平静参考值")
        metadata = self._metadata()[model_id]
        inputs = reference_inputs(field, self._traces(outcome, model_id), metadata)
        try:
            resolved = resolve_inputs(inputs, values)
            request = quiet_request(field.request)
            manual_values(request, metadata, resolved)
        except ValueError as error:
            raise ApiError(str(error)) from error
        models = self.workspace.simulation.models

        def operation(report: Any, cancelled: Event) -> dict[str, Any]:
            with operation_context(report, cancelled):
                report("计算平静参考")
                run = run_reference(models, field, resolved)
                checkpoint()
                delta = perturbation_delta(field, run.field)
            stats = perturbation_stats(delta)
            record = PerturbationRecord(
                field,
                delta,
                resolved,
                stats,
                run.field.run_id,
                datetime.now(UTC),
            )
            note = None
            try:
                self.perturbation_store.save(
                    field,
                    kind=kind,
                    delta=delta,
                    inputs=resolved,
                    stats=stats,
                    reference_run_id=run.field.run_id,
                    axis=outcome.axis if isinstance(outcome, SectionOutcome) else None,
                    fixed=outcome.fixed if isinstance(outcome, SectionOutcome) else None,
                    resolution_deg=(
                        outcome.resolution_deg if isinstance(outcome, SectionOutcome) else None
                    ),
                )
            except (OSError, ValueError, StorageError) as error:
                logger.exception("Failed to persist the perturbation for run %s", field.run_id)
                note = f"扰动值未保存到数据根：{error}"
            else:
                record = replace(record, persisted=True)
            self.perturbations[self._perturbation_key(field)] = record
            return {
                **self._perturbation_payload(entry, (note,) if note else ()),
                "workspace_id": self.workspace_id,
                "result_id": entry.result_id,
                "run_id": field.run_id,
            }

        return self._start("perturbation", operation).view()

    @staticmethod
    def _perturbation_key(field: DensityField) -> str:
        """A run ID when available; unregistered results still share the panel."""
        return field.run_id or f"unregistered:{field.model_id}"

    @staticmethod
    def _record_from_stored(field: DensityField, stored: StoredPerturbation) -> PerturbationRecord:
        return PerturbationRecord(
            field,
            stored.delta,
            stored.inputs,
            stored.stats,
            stored.reference_run_id,
            stored.created_at,
            True,
        )

    def _perturbation_records(
        self, outcome: SeriesOutcome, kind: PerturbationKind
    ) -> tuple[list[tuple[DensityField, PerturbationRecord]], list[str]]:
        """Records for the current fields, restoring saved ones run by run."""
        axis = outcome.axis if isinstance(outcome, SectionOutcome) else None
        fixed = outcome.fixed if isinstance(outcome, SectionOutcome) else None
        resolution = outcome.resolution_deg if isinstance(outcome, SectionOutcome) else None
        records: list[tuple[DensityField, PerturbationRecord]] = []
        problems: list[str] = []
        for field in outcome.fields:
            key = self._perturbation_key(field)
            record = self.perturbations.get(key)
            if record is None:
                loaded = self.perturbation_store.load(
                    field, kind, axis=axis, fixed=fixed, resolution_deg=resolution
                )
                if loaded.problem:
                    name = str(field.calculation_metadata.get("model_name", field.model_id))
                    problems.append(f"{name}：{loaded.problem}")
                if loaded.record is not None:
                    record = self._record_from_stored(field, loaded.record)
                    self.perturbations[key] = record
            if record is not None:
                records.append((field, record))
        return records, problems

    def _perturbation_record_for(
        self,
        field: DensityField,
        kind: PerturbationKind,
        *,
        axis: str | None = None,
        fixed: float | None = None,
        resolution_deg: int | None = None,
    ) -> tuple[PerturbationRecord | None, str | None]:
        """One field's record from memory or disk, with a load problem if any.

        剖面的指纹包含方向、固定坐标与分辨率，因此查剖面记录必须一并传入；
        只按 ``run_id`` 命中是不够的，读盘时会用这些值重算指纹来确认数组确实
        属于这条剖面。
        """
        key = self._perturbation_key(field)
        record = self.perturbations.get(key)
        if record is not None:
            return record, None
        loaded: LoadOutcome = self.perturbation_store.load(
            field, kind, axis=axis, fixed=fixed, resolution_deg=resolution_deg
        )
        if loaded.problem:
            return None, loaded.problem
        if loaded.record is None:
            return None, None
        record = self._record_from_stored(field, loaded.record)
        self.perturbations[key] = record
        return record, None

    def _perturbation_payload(
        self, entry: ResultEntry, notes: Sequence[str] = ()
    ) -> dict[str, Any]:
        outcome = cast(SeriesOutcome, entry.outcome)
        kind_name = cast(PerturbationKind, entry.kind)
        records, problems = self._perturbation_records(outcome, kind_name)
        empty: dict[str, Any] = {
            "image": None,
            "width": 0,
            "height": 0,
            "rows": [],
            "columns": [],
            "kind": kind_name,
        }
        if not records:
            return {
                **empty,
                "diagnostics": ["尚无扰动值结果", *notes, *problems],
            }
        from thermodensity.visualization.perturbation import draw_perturbation_deltas
        from thermodensity.web.render import png_data_url

        figure = draw_perturbation_deltas(
            [field for field, _record in records],
            [record.delta for _field, record in records],
            axis=outcome.axis if isinstance(outcome, SectionOutcome) else None,
        )
        image, width, height = png_data_url(figure)
        lines = [
            "Δρ = 当前结果 − 平静参考：参考运行保留同一 UTC 轴与空间位置，"
            "只把该模型实际使用的空间环境驱动换成下方常量，按 Manual 模式重新计算并单独登记。"
            "算出的 Δρ 按源运行 ID 保存在数据根的 perturbations/ 下，结果列表刷新后仍可恢复。",
            *notes,
            *problems,
        ]
        rows = []
        for field, record in records:
            name = str(field.calculation_metadata.get("model_name", field.model_id))
            reference_id = record.reference_run_id or "未登记"
            drivers = _constant_text(record.inputs)
            state = "已保存" if record.persisted else "仅本次会话"
            lines.append(f"{name} · 参考运行 {reference_id} · 常量驱动 {drivers} · {state}")
            rows.append(
                [
                    name,
                    reference_id,
                    f"{record.stats.minimum:.6e}",
                    f"{record.stats.maximum:.6e}",
                    f"{record.stats.mean:.6e}",
                    f"{record.stats.median:.6e}",
                    f"{record.stats.rms:.6e}",
                ]
            )
        return {
            "kind": kind_name,
            "image": image,
            "width": width,
            "height": height,
            "columns": [
                "模型",
                "参考运行 ID",
                "最小 Δρ",
                "最大 Δρ",
                "均值 Δρ",
                "中位数 Δρ",
                "RMS Δρ",
            ],
            "rows": rows,
            "diagnostics": lines,
        }

    def _record_for_field(self, field: DensityField) -> dict[str, Any]:
        for entry in self.library.entries("grid"):
            record = record_for(entry.outcome, field.run_id)
            if record is not None:
                return record
        if self.grid is not None:
            return record_for(self.grid, field.run_id) or {}
        return {}

    def _sample_fields(
        self, payload: Mapping[str, Any], comparison: bool
    ) -> tuple[DensityField, ...]:
        if "run_id" in payload or "run_ids" in payload:
            raise ApiError("请按画面顺序用 sample_run_ids 指定取样运行 ID")
        if "sample_run_ids" not in payload and comparison not in self._legacy_sample_ids:
            return self.grid.fields if self.grid else ()
        ids = payload.get("sample_run_ids", self._legacy_sample_ids.get(comparison))
        if (
            not isinstance(ids, list)
            or not 1 <= len(ids) <= 2
            or not all(isinstance(key, str) and key for key in ids)
        ):
            raise ApiError("请提供当前视图的运行 ID")
        retained = {
            field.run_id: field for entry in self.library.entries("grid") for field in entry.fields
        }
        if any(key not in retained for key in ids):
            raise ApiError("取样的运行结果已失效，请刷新视图")
        fields = tuple(retained[key] for key in ids)
        if len(fields) == 2:
            self._require_same_grid(*fields)
        return fields

    def sample(self, payload: dict[str, Any]) -> dict[str, Any]:
        comparison = payload.get("page") == "comparison"
        fields = self._sample_fields(payload, comparison)
        if not fields:
            raise ApiError("暂无全球结果可采样")
        request = self._grid_request(fields[0])
        latitude = _coordinate(payload.get("latitude"), "纬度", 90)
        longitude = _coordinate(payload.get("longitude"), "经度", 180)
        index = nearest_grid_point(request.grid, latitude, longitude)
        if index is None:
            raise ApiError("经纬度超出范围")
        row, column = index
        moments = [cast(datetime, field.time_utc.flat[0]) for field in fields]
        mixed = len(fields) == 2 and not self._same_time_altitude(*fields)
        reference = fields[1] if comparison and len(fields) == 2 else None
        aligned = reference is not None and self._aligned(fields)
        reference_density = (
            float(np.asarray(reference.density_kg_m3)[index]) if aligned and reference else None
        )
        rows = []
        names = model_labels(fields)
        for field, moment, name in zip(fields, moments, names, strict=True):
            record = self._record_for_field(field)
            sources = sorted({trace.data_source for trace in field.driver_metadata})
            if mixed:
                name = f"{name} · {moment.isoformat()} · {float(field.altitude_km.flat[0]):g} km"
            density = float(np.asarray(field.density_kg_m3)[index])
            driver = (
                f"{record.get('driver_mode')} / {record.get('provider_id')} / {', '.join(sources)}"
            )
            if comparison:
                if reference_density is None:
                    deviations = ["—", "—"]
                else:
                    absolute, relative = single_deviation(reference_density, density)
                    deviations = [
                        _deviation_text(absolute),
                        _deviation_text(relative, percent=True),
                    ]
                rows.append([name, f"{density:.12e}", *deviations, driver])
            else:
                rows.append([name, f"{density:.12e}", driver])
        latitude_text = f"{request.grid.latitude[row]:g}"
        longitude_text = f"{request.grid.longitude[column]:g}"
        tail = (
            " · 逐行标注各自 UTC 与高度"
            if mixed
            else f" · {request.time_utc.isoformat()} · {request.altitude_km:g} km"
        )
        if comparison:
            if reference is None:
                tail += " · 选择结果 B 后可计算偏差"
            elif aligned:
                tail += (
                    f" · 偏差参照 · {names[1]}（绝对偏差 = 模型 − {names[1]}，"
                    "相对偏差以参照密度为分母）"
                )
            else:
                tail += " · 两组结果未对齐，不计算偏差（差值需同一 UTC、高度与网格）"
        return {
            "message": (
                f"采样纬度 {latitude_text}°，经度 {longitude_text}°"
                f" · 行 {row}，列 {column}（从 0 开始）{tail}"
            ),
            "rows": rows,
            "sample_run_ids": [field.run_id for field in fields],
            "row": row,
            "column": column,
        }

    def start_export(self, payload: dict[str, Any]) -> dict[str, Any]:
        outcome = self._grid_outcome(str(payload.get("result_id", "")))
        if outcome is None or not outcome.fields:
            raise ApiError("暂无可导出的全球结果")
        directory = self._export_directory(payload, "grid")
        scale = cast(Scale, str(payload.get("scale", "log10")))
        requested_projection = str(payload.get("projection", "plate_carree"))
        if requested_projection not in ("plate_carree", "robinson"):
            raise ApiError("球面视图不支持导出，请选择 Plate Carrée 或 Robinson")
        projection = cast(Projection, requested_projection)
        limits = payload.get("limits")
        color_limits = None
        if isinstance(limits, (list, tuple)) and len(limits) == 2:
            try:
                color_limits = validate_color_limits((float(limits[0]), float(limits[1])))
            except (TypeError, ValueError) as error:
                raise ApiError("手动色标需填写有限上下限，且下限小于上限") from error
        workspace = self.workspace

        def operation(report: Any, cancelled: Event) -> dict[str, Any]:
            with operation_context(report, cancelled):
                path = workspace.export.export(
                    outcome.fields,
                    directory,
                    scale=scale,
                    projection=projection,
                    color_limits=color_limits,
                    progress=report,
                    before_publish=lambda: report(BEGIN_PUBLICATION),
                )
            summary = path / "summary.json"
            count = 0
            if summary.is_file():
                count = len(json.loads(summary.read_text(encoding="utf-8"))["files"])
            return {"path": str(path), "count": count}

        return self._start("export", operation).view()

    def _export_directory(self, payload: dict[str, Any], prefix: str) -> Path:
        value = payload.get("directory")
        if isinstance(value, str) and value.strip():
            directory = resolve_portable_path(value, self.preferences.base_dir)
        else:
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            directory = self.settings.data_root / "exports" / f"{prefix}-{stamp}"
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise ApiError(f"无法创建导出目录：{error}") from error
        return directory

    # ------------------------------------------------------------------ history

    def history(self, query: dict[str, str]) -> dict[str, Any]:
        offset = int(query.get("offset", "0"))
        if offset < 0:
            raise ApiError("历史记录偏移量不能为负")
        runs = self.workspace.history.list_runs(
            model=query.get("model") or None, task=query.get("task") or None, offset=offset
        )
        metadata = self._ordered_models()
        return {
            "runs": [
                {
                    key: run[key]
                    for key in (
                        *HISTORY_COLUMNS,
                        "started_at_utc",
                        "group_id",
                        "result_kind",
                        "axis",
                    )
                }
                for run in runs
            ],
            "models": [{"id": item.model_id, "name": item.model_name} for item in metadata],
        }

    def select_runs(self, run_ids: Any) -> tuple[str, ...]:
        if not isinstance(run_ids, list) or not run_ids:
            raise ApiError("请选择一至两个运行记录")
        ids = [str(item) for item in run_ids]
        if not 1 <= len(ids) <= 2:
            raise ApiError("请选择一至两个运行记录")
        records = [self.workspace.history.details(run_id) for run_id in ids]
        if len(records) == 2 and (
            records[0]["task_id"] is None or records[0]["task_id"] != records[1]["task_id"]
        ):
            raise ApiError("请选择同一任务下的两个模型或一条运行")
        records.sort(
            key=lambda row: (
                row["started_at_utc"] is None,
                row["started_at_utc"] or row["run_id"],
                str(row["run_id"]),
            )
        )
        return tuple(str(row["run_id"]) for row in records)

    def history_details(self, run_ids: Any) -> dict[str, Any]:
        ids = self.select_runs(run_ids)
        return {"details": [self.workspace.history.details(run_id) for run_id in ids]}

    def start_history_open(self, run_ids: Any) -> dict[str, Any]:
        ids = self.select_runs(run_ids)
        workspace = self.workspace

        def operation(report: Any, cancelled: Event) -> dict[str, Any]:
            with operation_context(report, cancelled):
                checkpoint()
                groups = workspace.history.groups(1, ids[0])
                checkpoint()
                group = groups[0] if groups else None
                if group and group["kind"] == "grid" and group["ids"] != list(ids):
                    group = None  # Opening one member of a grid group creates a separate view.
                outcome = (
                    self._read_group(group)
                    if group
                    else GridOutcome.restore(workspace.history, ids)
                )
                checkpoint()
                # Prepare the response too. A broken preview must not displace a good result.
                kind: ResultKind
                if isinstance(outcome, GridOutcome):
                    kind, payload = "grid", self._grid_payload(outcome)
                elif isinstance(outcome, SectionOutcome):
                    kind, payload = "section", self._section_payload(outcome)
                else:
                    kind, payload = "series", self._series_payload(outcome)

            with self._lock:
                report(BEGIN_PUBLICATION)
                entry = self.library.add(
                    kind,
                    outcome,
                    result_id=group["group_id"] if group else None,
                    created_at=group["created_at"] if group else None,
                )
                setattr(self, kind, outcome)
                self.last_output = kind
                self._legacy_sample_ids.clear()
                self.perturbations.clear()
                payload["result_id"] = entry.result_id
            return payload

        return self._start("open", operation).view()

    def start_history_rerun(self, run_ids: Any) -> dict[str, Any]:
        ids = self.select_runs(run_ids)
        workspace = self.workspace
        disabled = self.preferences.disabled("models")
        allow_sync = self.preferences.auto_sync

        def operation(report: Any, cancelled: Event) -> dict[str, Any]:
            from dataclasses import replace

            requests, manual, parents = workspace.history.prepare_rerun(ids)
            if len({job.model for job in requests}) != len(requests):
                raise ValueError("重跑的两个运行须属于不同模型")
            if any(job.model in disabled for job in requests):
                raise ValueError("请先在模型管理中启用所选模型")
            jobs = [
                replace(
                    job,
                    synchronize=job.driver_mode == DriverMode.DATABASE
                    and self._database_sync_allowed(job.model, job.synchronize and allow_sync),
                )
                for job in requests
            ]
            return self._execute_grid(jobs, manual, parents, report, cancelled)

        return self._start("rerun", operation).view()

    def _execute_grid(
        self,
        requests: list[GridRequest],
        manual: ManualDriversByModel,
        parents: dict[str, str],
        report: Any,
        cancelled: Event,
    ) -> dict[str, Any]:
        workspace = self.workspace
        task = workspace.simulation.create_task(
            requests, manual, progress=report, parents=parents, cancellation=cancelled
        )
        report(task)
        with operation_context(report, cancelled):
            if cancelled.is_set():
                task.cancel()
            task.run()
        fields = task.completed_fields
        records = tuple(workspace.history.details(str(field.run_id)) for field in fields)
        self.grid = GridOutcome(fields, records)
        self._remember("grid", self.grid)
        self.series = None
        self.section = None
        self.perturbations.clear()
        self.last_output = "grid"
        return self._grid_payload()

    def _database_sync_allowed(self, model: str, allow_sync: bool) -> bool:
        if not allow_sync:
            return False
        registry = self.workspace.simulation.models.registry
        source = registry.get(model).get_metadata().database_sync_source
        return source is not None and source not in self.preferences.disabled("sources")

    # --------------------------------------------------------------------- data

    def overview(self) -> dict[str, Any]:
        workspace = self.workspace
        data = workspace.data.overview(workspace.history)
        frame = data.stored
        present = set(frame["source"])
        summary = " · ".join(
            f"{name.upper()} {'有记录' if name in present else '为空'}"
            for name in ("omni", "gfz", "kyoto", "jb2008")
        )
        if frame.empty:
            message = (
                f"DuckDB {data.size_bytes / 1024**2:.2f} MiB · {summary}\n"
                "当前库为空。可在数据同步页下载，或选择已有数据目录。\n"
            )
        else:
            message = (
                f"DuckDB {data.size_bytes / 1024**2:.2f} MiB · {summary}\n"
                f"已存 UTC {frame.first_utc.min()} → {frame.last_utc.max()} · "
                f"最近更新 {frame.updated_utc.max()}\n"
            )
        message += "起止时间表示已有记录范围。请用数据同步页检查指定区间是否连续完整。"
        recent = ["最近运行、警告与错误"]
        for row in data.runs:
            recent.append(
                f"{row['started_at_utc']} · {row['model_name']} · {row['status']}"
                + (f" · {row['error_message']}" if row["error_message"] else "")
            )
            recent.extend(f"    警告：{warning}" for warning in row["warnings"])
        failures = data.downloads[data.downloads["status"] == "failed"].drop_duplicates("job_id")
        for failed in failures.itertuples():
            recent.append(
                f"{failed.finished_at_utc} · {failed.source}/{failed.product_id}"
                f" · {failed.error_message}"
            )
        metadata = self._ordered_models()
        return {
            "message": message,
            "stored": _rows(
                frame,
                (
                    "source",
                    "product_id",
                    "cadence_seconds",
                    "first_utc",
                    "last_utc",
                    "rows",
                    "nonnull_rows",
                    "updated_utc",
                ),
                (
                    "来源",
                    "产品",
                    "秒",
                    "最早 UTC",
                    "最晚 UTC",
                    "记录",
                    "非空",
                    "最近更新 UTC",
                ),
            ),
            "coverage": _rows(
                data.coverage,
                (
                    "source",
                    "product_id",
                    "parameter",
                    "start_utc",
                    "end_utc",
                    "complete",
                    "missing_spans",
                    "stale_spans",
                    "checked_at_utc",
                ),
                (
                    "来源",
                    "产品",
                    "参数",
                    "开始 UTC",
                    "结束 UTC",
                    "无缺口",
                    "缺口数",
                    "待更新段",
                    "检查时间 UTC",
                ),
            ),
            "models": [
                f"{model.model_name} · {model.status} · 验证 {model.validation_status}\n"
                f"许可 {model.license_status}"
                for model in metadata
            ],
            "recent": recent,
        }

    def start_browse(self, payload: dict[str, Any]) -> dict[str, Any]:
        window = utc_window(payload)
        filters: dict[str, Any] = {}
        if payload.get("source"):
            filters["source"] = str(payload["source"])
        if payload.get("product_id"):
            filters["product_id"] = str(payload["product_id"])
        if payload.get("cadence_seconds"):
            filters["cadence_seconds"] = int(payload["cadence_seconds"])
        parameters = payload.get("parameters")
        if isinstance(parameters, list) and parameters:
            filters["parameters"] = [str(item) for item in parameters]
        scoped = "workspace_id" in payload

        def operation(_report: Any, _cancelled: Event) -> dict[str, Any]:
            result = workspace.data.browse(window, filters)  # type: ignore[arg-type]
            panel = self._browse_payload(result, window)
            query_id = uuid4().hex
            with self._lock:
                # Old single-panel clients have no query ID. Only allow that
                # fallback while every possible table has identical records.
                legacy = not scoped and (
                    not self._browse_results
                    or (
                        self.browse_result is not None
                        and self.browse_result.records.equals(result.records)
                    )
                )
                self.browse_result = result if legacy else None
                self._browse_results[query_id] = result
                if len(self._browse_results) > BROWSE_RESULT_LIMIT:
                    self._browse_results.pop(next(iter(self._browse_results)))
            return {**panel, "workspace_id": workspace_id, "query_id": query_id}

        with self._lock:
            workspace, workspace_id = self.workspace, self.workspace_id
            if scoped and payload["workspace_id"] != workspace_id:
                raise ApiError("工作区已变更，请刷新页面后重新查询", 409)
            return self._start("browse", operation).view()

    def _selected_browse(self, selection: Mapping[str, Any]) -> BrowseResult | None:
        """Never substitute a different query when a panel expires."""
        with self._lock:
            if "query_id" not in selection and "workspace_id" not in selection:
                if self.browse_result is not None or not self._browse_results:
                    return self.browse_result
            elif selection.get("workspace_id") == self.workspace_id:
                key = selection.get("query_id")
                if isinstance(key, str) and key in self._browse_results:
                    return self._browse_results[key]
            raise ApiError("环境查询已失效或未指定，请重新查询本地记录", 409)

    def _browse_payload(self, result: BrowseResult, window: TimeWindow) -> dict[str, Any]:
        from thermodensity.web.render import browse_view

        count = len(result.records)
        columns = (
            "time_utc",
            "parameter",
            "value",
            "unit",
            "quality_flag",
            "processing_level",
            "source",
            "product_id",
            "cadence_seconds",
            "version_code",
            "source_url",
            "raw_path",
        )
        names = (
            "UTC",
            "参数",
            "值",
            "单位",
            "质量",
            "处理级别",
            "来源",
            "产品",
            "秒",
            "版本",
            "来源 URL",
            "原始文件",
        )
        plotted_parameters = len({item.parameter for item in result.series})
        message = (
            f"共 {count:,} 条 · {plotted_parameters} 个参数按行绘图"
            f" · 表格前 {min(1000, count):,} 条 · CSV 含本次查询全部记录 · 缺测处断线"
            if count
            else "该区间或筛选条件没有本地记录。可在数据同步页检查缺口。"
        )
        payload = _rows(result.records.head(1000).fillna(""), columns, names)
        payload.update(
            message=message,
            count=count,
            plotted=result.plotted,
            window={"start": _utc_text(window.start), "end": _utc_text(window.end)},
        )
        payload.update(browse_view(result, window))
        return payload

    def browse_probe(self, query: dict[str, str]) -> dict[str, Any]:
        """Nearest real samples at a hovered instant, read from the plotted result."""
        result = self._selected_browse(query)
        if result is None or not result.series:
            raise ApiError("请先查询本地记录")
        parameter = str(query.get("parameter", "")).strip()
        if not parameter:
            raise ApiError("缺少参数名")
        rows = [item for item in result.series if item.parameter == parameter]
        if not rows:
            raise ApiError("该参数不在当前查询结果中")
        moment = utc_input(str(query.get("time", "")).strip(), "取样 UTC 时刻无效")
        samples: list[dict[str, Any]] = []
        closest: tuple[float, Any] | None = None
        for series in rows:
            found = nearest_observation(series, moment)
            if found is None:
                continue
            stamp, value = found
            distance = abs((stamp - moment).total_seconds())
            samples.append({"label": series.label, "time": _utc_text(stamp), "value": float(value)})
            if closest is None or distance < closest[0]:
                closest = (distance, stamp)
        return {
            "parameter": parameter,
            "unit": rows[0].unit,
            "time": _utc_text(closest[1]) if closest else None,
            "samples": samples,
        }

    def start_browse_export(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            return self._start_browse_export(payload)

    def _start_browse_export(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = self._selected_browse(payload)
        if result is None or result.records.empty:
            raise ApiError("请先查询本地记录")
        value = payload.get("path")
        if isinstance(value, str) and value.strip():
            path = resolve_portable_path(value, self.preferences.base_dir)
            if path.suffix.lower() != ".csv":
                raise ApiError("导出文件须以 .csv 结尾")
        else:
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            path = self.settings.data_root / "exports" / f"observations-{stamp}-{uuid4().hex}.csv"
        workspace = self.workspace

        def operation(_report: Any, _cancelled: Event) -> dict[str, Any]:
            return {"path": str(workspace.data.export_csv(path, result))}

        return self._start("browse_export", operation).view()

    def start_sync(self, payload: dict[str, Any]) -> dict[str, Any]:
        product = self._product(payload)
        window = utc_window(payload)
        try:
            mode = SyncMode(str(payload.get("mode", "offline")))
        except ValueError as error:
            raise ApiError("未知同步模式") from error
        workspace = self.workspace
        disabled = self.preferences.disabled("sources")
        if mode != SyncMode.OFFLINE and product.source in disabled:
            raise ApiError(f"数据源 {product.source} 已停用，请启用后再发送请求")

        def operation(report: Any, cancelled: Event) -> dict[str, Any]:
            with operation_context(report, cancelled):
                result = workspace.data.sync(product, window, mode, disabled)
            return self._sync_payload(result, workspace.data.jobs())

        return self._start("sync", operation).view()

    def _product(self, payload: dict[str, Any]) -> Product:
        source = str(payload.get("source", ""))
        product_id = str(payload.get("product_id", ""))
        for product in self.workspace.data.products:
            if (product.source, product.product_id) == (source, product_id):
                return product
        raise ApiError(f"找不到产品 {source}/{product_id}")

    def sync_overview(self) -> dict[str, Any]:
        overview = self.workspace.data.sync_overview(self.preferences.disabled("sources"))
        return asdict(overview)

    def sync_coverage(self, source: str | None = None) -> dict[str, Any]:
        """Return the per-day coverage calendar, optionally for one source only."""
        selected = (source or "").strip() or None
        known = {item.source for item in self.workspace.data.products}
        if selected is not None and selected not in known:
            raise ApiError(f"未知数据源 {selected}")
        calendar = self.workspace.data.coverage_calendar(selected)
        return {**asdict(calendar), "total_samples": calendar.total_samples}

    def start_sync_batch(self, payload: dict[str, Any]) -> dict[str, Any]:
        scope = str(payload.get("scope", "source"))
        if scope not in {"source", "all"}:
            raise ApiError("未知操作范围")
        mode_name = str(payload.get("mode", "missing"))
        mode = SYNC_MODES.get(mode_name)
        if mode is None:
            raise ApiError("未知下载方式")
        window = utc_window(payload)
        products = self.workspace.data.products
        disabled = self.preferences.disabled("sources")
        if scope == "source":
            source = str(payload.get("source", ""))
            selected = tuple(item for item in products if item.source == source)
            if not selected:
                raise ApiError(f"未知数据源 {source}")
            if mode != SyncMode.OFFLINE and source in disabled:
                raise ApiError(f"数据源 {source} 已停用，请启用后再发送请求")
        else:
            selected = tuple(products)
            if mode != SyncMode.OFFLINE and all(item.source in disabled for item in selected):
                raise ApiError("全部数据源均已停用，请先启用至少一个数据源")

        def operation(report: Any, cancelled: Event) -> dict[str, Any]:
            with operation_context(report, cancelled):
                outcomes = self.workspace.data.sync_products(selected, window, mode, disabled)
            return self._batch_sync_payload(
                scope, mode_name, window, outcomes, self.workspace.data.jobs()
            )

        return self._start("sync", operation).view()

    @staticmethod
    def _batch_sync_payload(
        scope: str,
        mode_name: str,
        window: TimeWindow,
        outcomes: Sequence[SyncOutcome],
        jobs: Any,
    ) -> dict[str, Any]:
        lines = [
            f"{SYNC_MODE_NAMES[mode_name]} · "
            f"{'所选数据源' if scope == 'source' else '全部数据源'} · "
            f"{_utc_text(window.start)} → {_utc_text(window.end)}"
        ]
        target_rows: list[list[Any]] = []
        failed: list[str] = []
        downloaded = empty = failures = skipped = written = 0
        for outcome in outcomes:
            product = outcome.product
            label = f"{product.source}/{product.product_id}"
            rows = 0
            if outcome.skipped is not None:
                skipped += 1
                state, detail = "已跳过", outcome.skipped
            elif outcome.error is not None:
                failures += 1
                failed.append(f"{label} · {outcome.error}")
                state, detail = "失败", outcome.error
            else:
                result = cast(SyncResult, outcome.result)
                report = result.after
                rows = sum(item.rows for item in result.jobs)
                written += rows
                errors = [item.error for item in result.jobs if item.error]
                missing = sorted(
                    {
                        span.parameter
                        for span in report.spans
                        if span.state != CoverageState.AVAILABLE
                    }
                )
                if errors:
                    failures += 1
                    failed.append(f"{label} · {errors[0]}")
                    state = "失败" if not rows else "部分失败"
                    detail = f"{len(errors)} 个下载任务失败：{errors[0]}"
                elif result.jobs and not rows:
                    empty += 1
                    state = "未返回观测"
                    detail = "请核对产品的可用时段"
                    if missing:
                        detail += "，仍有缺口：" + "、".join(missing)
                elif result.jobs:
                    downloaded += 1
                    state = "已下载" if report.complete else "已下载 · 含缺口"
                    detail = "覆盖完整" if report.complete else "仍有缺口：" + "、".join(missing)
                elif mode_name == "check":
                    state = "覆盖完整" if report.complete else "含缺口"
                    detail = "覆盖完整" if report.complete else "仍有缺口：" + "、".join(missing)
                else:
                    state = "无需下载" if report.complete else "无需下载 · 含缺口"
                    detail = "覆盖完整" if report.complete else "仍有缺口：" + "、".join(missing)
                if any(span.archived_fill for span in report.spans):
                    detail += "。含 OMNI 官方填充值，仍按缺测处理"
            target_rows.append([product.source, product.product_id, state, rows, detail])
            lines.append(f"{label} · {state} · 写入 {rows:,} 条 · {detail}")
        lines.append(
            f"合计 {len(outcomes)} 个产品 · 写入 {written:,} 条 · "
            f"下载 {downloaded} 个 · 未返回观测 {empty} 个 · 失败 {failures} 个 · 跳过 {skipped} 个"
        )
        payload: dict[str, Any] = {
            "scope": scope,
            "mode": mode_name,
            "mode_label": SYNC_MODE_NAMES[mode_name],
            "window": {"start": _utc_text(window.start), "end": _utc_text(window.end)},
            "lines": lines,
            "failed": failed,
            "complete": failures == 0
            and all(
                item.result is not None and item.result.after.complete
                for item in outcomes
                if item.skipped is None
            ),
            "targets": {
                "columns": ["来源", "产品", "状态", "写入记录", "说明"],
                "rows": target_rows,
            },
            "jobs": _rows(jobs, SYNC_JOB_COLUMNS, SYNC_JOB_NAMES),
            "summary": {
                "products": len(outcomes),
                "downloaded": downloaded,
                **({"empty": empty} if empty else {}),
                "failed": failures,
                "skipped": skipped,
                "rows": written,
            },
        }
        return payload

    @staticmethod
    def _sync_payload(result: SyncResult, jobs: Any) -> dict[str, Any]:
        report = result.after
        lines = [
            f"{report.product.source}/{report.product.product_id} · "
            + (
                "指定采样点覆盖完整"
                if report.complete and report.spans
                else "含缺口"
                if report.spans
                else "区间内没有该分辨率的采样边界"
            )
        ]
        lines.extend(
            f"{job.job_id} · {job.error or f'写入 {job.rows:,} 条'}" for job in result.jobs
        )
        if result.jobs and not any(job.rows or job.error for job in result.jobs):
            lines.append("未返回观测，请核对产品的可用时段")
        lines.extend(
            f"{span.parameter} · {span.state} · [{span.window.start}, {span.window.end})"
            for span in report.spans
        )
        return {
            "lines": lines,
            "failed": [job.error for job in result.jobs if job.error],
            "complete": bool(result.after.complete),
            "jobs": _rows(jobs, SYNC_JOB_COLUMNS, SYNC_JOB_NAMES),
        }

    def sync_jobs(self) -> dict[str, Any]:
        jobs = self.workspace.data.jobs()
        return _rows(jobs, SYNC_JOB_COLUMNS, SYNC_JOB_NAMES)

    def set_windows(self, payload: dict[str, Any]) -> dict[str, Any]:
        moment = utc_input(payload.get("time", ""))
        windows = self.workspace.data.set_windows(moment)
        return {
            "windows": [
                {
                    "source": product.source,
                    "product_id": product.product_id,
                    "start": window.start.isoformat(),
                    "end": window.end.isoformat(),
                }
                for product, window in windows.items()
            ]
        }

    # ----------------------------------------------------------------- settings

    def update_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        allowed = {"source", "model", "enabled", "auto_sync", "parameter_order"}
        if not payload or not payload.keys() <= allowed:
            raise ApiError("设置请求为空或含有未知字段")
        toggles = {key + "s": payload[key] for key in ("source", "model") if key in payload}
        if bool(toggles) != ("enabled" in payload):
            raise ApiError("切换数据源或模型时须同时指定标识和 enabled")
        enabled = _boolean(payload["enabled"], "enabled") if toggles else False
        auto_sync = _boolean(payload["auto_sync"], "auto_sync") if "auto_sync" in payload else None
        order = None
        if "parameter_order" in payload:
            order = payload["parameter_order"]
            if not isinstance(order, list) or not all(isinstance(item, str) for item in order):
                raise ApiError("参数顺序必须是字符串数组")
            if len(set(order)) != len(order) or not set(order) <= set(FIELDS):
                raise ApiError("参数顺序包含未知或重复的参数")
        with self._lock:
            if "sources" in toggles:
                source = toggles["sources"]
                if not isinstance(source, str) or not any(
                    product.source == source for product in self.workspace.data.products
                ):
                    raise ApiError("数据源标识无效，请重新选择")
            if "models" in toggles:
                model = toggles["models"]
                if not isinstance(model, str) or model not in self._metadata():
                    raise ApiError("模型标识无效，请重新选择")
            if "sources" in toggles or auto_sync is not None:
                self.ensure_idle()
            self.preferences.apply_settings(toggles, enabled, auto_sync, order)
            return self.bootstrap()

    def set_root(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.preferences.root_pinned:
            raise ApiError("此会话由 THERMODENSITY_DATA_ROOT 指定数据根，不能切换")
        value = payload.get("data_root")
        if not isinstance(value, str) or not value.strip():
            raise ApiError("请填写数据根目录")
        path = resolve_portable_path(value, self.preferences.base_dir)
        with self._lock:
            if self._job is not None and self._job.active:
                raise ApiError("请等待后台任务结束后再切换数据根", 409)
            settings = AppSettings.model_validate({**self.settings.model_dump(), "data_root": path})
            try:
                workspace = DesktopWorkspace.open(settings)
            except Exception as error:
                raise ApiError(f"无法打开数据根：{error}", 500) from error
            # Restore and prepare the new session before committing the root.
            # No fallible I/O belongs between the preference write and publication.
            try:
                pending = StudioState(workspace.settings, self.preferences, workspace)
                response = pending.bootstrap()
                response["preferences"]["data_root"] = response["data_root"]
                self.preferences.set_data_root(workspace.settings.data_root)
            except Exception as error:
                try:
                    workspace.close()
                except Exception:
                    logger.exception("Failed to close the rejected workspace")
                raise ApiError(f"切换工作区失败，仍使用原数据根：{error}") from error

            previous = self.workspace
            self.workspace_id = pending.workspace_id
            self.manual_files = pending.manual_files
            self.workspace = workspace
            self.settings = pending.settings
            self.grid, self.series, self.section = pending.grid, pending.series, pending.section
            self.library = pending.library
            self.last_output = pending.last_output
            self.perturbations.clear()
            self.perturbation_store = pending.perturbation_store
            self._job = None
            self.browse_result = None
            self._browse_results.clear()
            self._legacy_sample_ids.clear()
            self._globe_cache.clear()
        try:
            previous.close()
        except Exception:
            logger.exception("Failed to close the previous workspace")
        return response

    def close(self) -> None:
        with self._lock:
            job = self._job
        if job is not None and job.active:
            job.cancel()
        self.workspace.close()


def _utc_text(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def _rows(frame: Any, columns: Sequence[str], names: Sequence[str]) -> dict[str, Any]:
    selected = frame.loc[:, list(columns)]
    return {
        "columns": list(names),
        "rows": [list(row) for row in selected.itertuples(index=False, name=None)],
    }
