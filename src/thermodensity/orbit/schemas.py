"""Immutable, unit-explicit inputs shared by Python, JSON and the console."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    FiniteFloat,
    StrictBool,
    field_validator,
    model_validator,
)

from thermodensity.core.schemas import ProvenanceStatus, SourceRecord
from thermodensity.orbit.frames import EarthOrientation
from thermodensity.orbit.naming import simulation_name
from thermodensity.orbit.time_system import OrbitClock, utc

OrbitTimestamp = Annotated[datetime, BeforeValidator(utc)]
SYNTHETIC_DRIVER_SOURCE = "合成假设，可编辑"
# Only the exact distributed examples can be identified with certainty.
SYNTHETIC_CSV_DIGESTS = frozenset(
    {
        "656c18ac28201ff7b9c192f18f4c4cbda45a484541b430811aaf3c3b59231de1",
        "be66a7fc7c23fd51ce6b89564f352c510788f193bb4a5c2b1b503d0481b12b10",
    }
)


class FrozenInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class InitialState(FrozenInput):
    mode: Literal["elements", "cartesian", "geographic"]
    epoch: OrbitTimestamp
    frame: Literal["GCRS", "ITRS"] = "GCRS"
    a_km: FiniteFloat | None = None
    e: FiniteFloat | None = None
    i_deg: FiniteFloat | None = None
    raan_deg: FiniteFloat | None = None
    argp_deg: FiniteFloat | None = None
    nu_deg: FiniteFloat | None = None
    position_km: tuple[FiniteFloat, FiniteFloat, FiniteFloat] | None = None
    velocity_km_s: tuple[FiniteFloat, FiniteFloat, FiniteFloat] | None = None
    longitude_deg: FiniteFloat | None = None
    latitude_deg: FiniteFloat | None = None
    altitude_km: FiniteFloat | None = None
    speed_km_s: FiniteFloat | None = None
    heading_deg: FiniteFloat | None = None
    flight_path_deg: FiniteFloat | None = None
    velocity_kind: Literal["earth_relative", "inertial_enu"] | None = None

    @model_validator(mode="after")
    def check_representation(self) -> "InitialState":
        utc(self.epoch)
        groups = {
            "elements": ("a_km", "e", "i_deg", "raan_deg", "argp_deg", "nu_deg"),
            "cartesian": ("position_km", "velocity_km_s"),
            "geographic": (
                "longitude_deg",
                "latitude_deg",
                "altitude_km",
                "speed_km_s",
                "heading_deg",
                "flight_path_deg",
                "velocity_kind",
            ),
        }
        for mode, fields in groups.items():
            for field in fields:
                value = getattr(self, field)
                if (mode == self.mode) != (value is not None):
                    raise ValueError(
                        f"initial_state.{field}: missing or conflicts with {self.mode}"
                    )
        if self.mode != "cartesian" and self.frame != "GCRS":
            raise ValueError("initial_state.frame: only Cartesian input accepts ITRS")
        return self


class EopConfig(FrozenInput):
    mode: Literal["iers", "simplified_zero"]
    source: str = Field(min_length=1, max_length=2000)
    samples: tuple[tuple[OrbitTimestamp, FiniteFloat, FiniteFloat, FiniteFloat], ...] = ()
    predicted: bool = False

    def provider(self) -> EarthOrientation:
        return EarthOrientation(self.mode, self.source, self.samples, self.predicted)


class Parameter(FrozenInput):
    mode: Literal["constant", "series"] = "constant"
    unit: str
    value: FiniteFloat | None = None
    interpolation: Literal["step", "linear"] = "step"
    samples: tuple[tuple[OrbitTimestamp, FiniteFloat], ...] = ()
    source: str = Field(min_length=1, max_length=2000)
    file_sha256: str | None = None

    @model_validator(mode="after")
    def check_samples(self) -> "Parameter":
        if self.mode == "constant":
            if self.value is None or self.samples:
                raise ValueError("parameter: constant requires value and no samples")
        else:
            if self.value is not None or len(self.samples) < 2:
                raise ValueError("parameter: series requires at least two samples and no value")
            times = [utc(t) for t, _ in self.samples]
            if any(a >= b for a, b in zip(times, times[1:], strict=False)):
                raise ValueError(
                    "parameter: UTC samples must be strictly increasing without duplicates"
                )
        return self


Digest = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


class Calibration(FrozenInput):
    sha256: Digest
    scale: Annotated[FiniteFloat, Field(gt=0.1, lt=3.0)]


class SpacecraftConfig(FrozenInput):
    calibration: Calibration | None = None
    parameterization: Literal["mass_area_cd", "area_mass_ratio_cd", "ballistic_coefficient"]
    mass_kg: Parameter | None = None
    area_m2: Parameter | None = None
    cd: Parameter | None = None
    area_mass_ratio_m2_kg: Parameter | None = None
    ballistic_coefficient_kg_m2: Parameter | None = None


class DriverSnapshot(FrozenInput):
    name: str
    components: tuple[Parameter, ...]
    sources: tuple[SourceRecord, ...]
    method: str | None = None


class OrbitSeries(FrozenInput):
    kind: Literal["state", "sp3", "density"]
    files: tuple[Digest, ...] = Field(min_length=1, max_length=256)
    satellite: str = Field(min_length=1, max_length=80, pattern=r"\S")
    source: str = Field(min_length=1, max_length=500, pattern=r"\S")
    purpose: Literal["observation", "synthetic", "numerical"]
    frame: Literal["ITRS", "GCRS"] = "ITRS"

    @model_validator(mode="after")
    def check_format(self) -> "OrbitSeries":
        if self.kind == "sp3":
            if self.frame != "ITRS" or len(self.satellite) != 3:
                raise ValueError("SP3 需要 ITRS 及三字符卫星编号")
        elif len(self.files) != 1:
            raise ValueError("CSV 仅可使用一个文件")
        return self


class ManualCSVReference(FrozenInput):
    format: Literal["csv-v1"]
    filename: str = Field(min_length=1, max_length=255)
    sha256: Digest
    declared: bool


class DriverQuality(FrozenInput):
    allow_provisional: StrictBool = True
    allow_unknown: StrictBool = True
    allow_interpolated: StrictBool = True
    allow_predicted: StrictBool = True


class EnvironmentConfig(FrozenInput):
    # Omitted on legacy requests so their serialized signatures and policies survive.
    synchronize: StrictBool | None = Field(default=None, exclude_if=lambda value: value is None)
    quality: DriverQuality | None = Field(default=None, exclude_if=lambda value: value is None)
    manual_csv: ManualCSVReference | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    kind: Literal["constant", "model", "series"]
    series: OrbitSeries | None = None
    sample_reference: OrbitSeries | None = None
    scenario: Literal["hypothetical", "historical", "forecast"]
    source: str = Field(min_length=1, max_length=2000)
    density_kg_m3: Annotated[FiniteFloat, Field(ge=0)] | None = None
    model: str | None = None
    driver_mode: Literal["manual", "database", "automatic"] = "manual"
    model_options: tuple[tuple[str, str], ...] = ()
    # Prepared MANUAL values, labelled at each DriverRequirement's model time tags.
    drivers: tuple[tuple[str, tuple[Parameter, ...]], ...] = ()
    snapshot: tuple[DriverSnapshot, ...] = ()
    snapshot_provider: str | None = None
    snapshot_status: ProvenanceStatus = ProvenanceStatus.PARTIAL
    # Old TMD snapshots froze both sides of each minute for left-hold sampling.
    # New database requests also interpolate the daily solar inputs by default.
    tmd_driver_interpolation: Literal["step", "minute_linear", "linear"] | None = Field(
        default_factory=lambda data: (
            ("step" if data["snapshot"] else "linear")
            if data["model"] == "tmd_resnet" and data["driver_mode"] == "database"
            else None
        ),
        exclude_if=lambda value: value is None,
    )
    issued_at: OrbitTimestamp | None = None
    valid_start: OrbitTimestamp
    valid_end: OrbitTimestamp

    def check_satellite(self, reference: OrbitSeries) -> None:
        for source in (self.series, self.sample_reference):
            if source and source.satellite != reference.satellite:
                raise ValueError("参考轨道与密度取样路径的卫星编号不一致")

    @model_validator(mode="after")
    def check_environment(self) -> "EnvironmentConfig":
        if self.kind == "series":
            if (
                not self.series
                or self.series.kind != "density"
                or self.model
                or self.density_kg_m3 is not None
                or self.drivers
                or self.snapshot
                or self.driver_mode != "manual"
                or self.model_options
                or self.issued_at
                or self.scenario
                != ("historical" if self.series.purpose == "observation" else "hypothetical")
            ):
                raise ValueError("密度序列仅支持历史观测或明确标记的对照样本，禁止混用或预报")
        elif self.series:
            raise ValueError("密度序列与当前模式冲突")
        if self.sample_reference and (
            self.kind != "model"
            or self.scenario == "forecast"
            or self.sample_reference.kind == "density"
        ):
            raise ValueError("沿参考轨道取样仅用于历史模型验证")
        if utc(self.valid_start) >= utc(self.valid_end):
            raise ValueError("environment: valid_end must follow valid_start")
        if self.kind == "constant" and (self.density_kg_m3 is None or self.model is not None):
            raise ValueError("environment: constant density requires density and no model")
        if self.kind == "model" and (not self.model or self.density_kg_m3 is not None):
            raise ValueError("environment: model requires model ID and no constant density")
        if self.manual_csv and (
            self.kind != "model"
            or not self.drivers
            or any(
                part.file_sha256 != self.manual_csv.sha256 or part.mode != "series"
                for _, parts in self.drivers
                for part in parts
            )
        ):
            raise ValueError("手动 CSV 的原件摘要与序列不一致")
        if self.driver_mode != "manual" and self.drivers:
            raise ValueError("environment: period drivers cannot be mixed with manual inputs")
        if (self.tmd_driver_interpolation is not None) != (
            self.model == "tmd_resnet" and self.driver_mode == "database"
        ):
            raise ValueError("environment.tmd_driver_interpolation: only for TMD Database")
        if self.snapshot and (
            self.driver_mode == "manual"
            or not self.snapshot_provider
            or len({s.name for s in self.snapshot}) != len(self.snapshot)
            or any(not s.sources for s in self.snapshot)
        ):
            raise ValueError("environment: invalid period driver snapshot")
        if self.scenario == "forecast" and self.issued_at is None:
            raise ValueError("environment: forecast requires issued_at")
        if self.issued_at is not None and utc(self.issued_at) > utc(self.valid_start):
            raise ValueError("environment: forecast issued_at exceeds valid_start")
        if self.kind == "constant" and self.scenario != "hypothetical":
            raise ValueError("environment: constant density is a synthetic hypothetical scenario")
        if self.scenario != "hypothetical" and any(
            part.source == SYNTHETIC_DRIVER_SOURCE for _, parts in self.drivers for part in parts
        ):
            raise ValueError(
                "environment: 历史回算/导入预报不能使用界面生成的合成默认驱动；"
                "请导入对应的 Manual 数据并记录真实来源，或选择假设情景"
            )
        if len(dict(self.drivers)) != len(self.drivers) or len(dict(self.model_options)) != len(
            self.model_options
        ):
            raise ValueError("environment: duplicate driver or model option")
        return self


class EarthGravity(FrozenInput):
    sha256: Digest
    degree: Literal[20, 40, 60, 90] = 60


class Forces(FrozenInput):
    j2: bool = True
    drag: bool = True
    corotation: bool = True
    egm96: EarthGravity | None = None

    @model_validator(mode="after")
    def distinct_gravity(self) -> "Forces":
        if self.j2 and self.egm96:
            raise ValueError("EGM96 includes J2, disable the separate J2 term")
        return self


class Integration(FrozenInput):
    max_step_s: Annotated[FiniteFloat, Field(gt=0, le=600)] = 60
    rtol: Annotated[FiniteFloat, Field(ge=1e-13, le=1e-5)] = 1e-10
    position_atol_m: Annotated[FiniteFloat, Field(gt=0, le=100)] = 1e-3
    velocity_atol_m_s: Annotated[FiniteFloat, Field(gt=0, le=1)] = 1e-6


class Assessment(FrozenInput):
    reference: OrbitSeries
    experiment: Literal["gravity", "baseline", "calibration", "density", "matrix"]
    group_id: str = Field(max_length=50)
    role: str = Field(max_length=100)
    daily: bool = False


class OrbitSimulationRequest(FrozenInput):
    assessment: Assessment | None = None
    schema_version: Literal[1] = 1
    name: str = Field(min_length=1, max_length=200)
    parent_run_id: str | None = None
    initial_state: InitialState
    spacecraft: SpacecraftConfig
    environment: EnvironmentConfig
    eop: EopConfig
    forces: Forces = Forces()
    integration: Integration = Integration()
    end: OrbitTimestamp
    output_step_s: Annotated[FiniteFloat, Field(ge=1e-6, multiple_of=1e-6)] = 60
    stop_altitude_km: Annotated[FiniteFloat, Field(ge=0)] = 120

    @field_validator("name")
    @classmethod
    def valid_name(cls, value: str) -> str:
        return simulation_name(value)

    @model_validator(mode="after")
    def check_window(self) -> "OrbitSimulationRequest":
        duration = OrbitClock(self.initial_state.epoch).validate_window(self.end)
        if duration > 180 * 86400 or (
            self.output_step_s < duration
            and round(duration * 1e6) > 300000 * round(self.output_step_s * 1e6)
        ):
            raise ValueError("output: maximum 180 days and 300001 output points")
        if self.forces.drag and not (
            utc(self.environment.valid_start) <= utc(self.initial_state.epoch)
            and utc(self.environment.valid_end) >= utc(self.end)
        ):
            raise ValueError(
                "environment: requested UTC window is not covered; extrapolation refused"
            )
        return self
