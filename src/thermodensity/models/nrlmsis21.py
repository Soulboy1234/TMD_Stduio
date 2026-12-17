"""NRLMSIS 2.1 from the pinned pymsis API. All output variables are already SI."""

from datetime import datetime, timedelta
from functools import cached_property
from importlib.metadata import version
from typing import cast

import numpy as np
import pymsis

from thermodensity.core.exceptions import ModelError
from thermodensity.core.schemas import (
    DensityField,
    DriverInterpolation,
    DriverMode,
    SimulationRequest,
    TimeArray,
)
from thermodensity.models.base import (
    DriverRequirement,
    ModelMetadata,
    ResolvedDrivers,
    ValidationReport,
    validate_altitude,
)


def midnight(stamp: datetime) -> datetime:
    return stamp.replace(hour=0, minute=0, second=0, microsecond=0)


def flux_day(stamp: datetime) -> tuple[datetime, ...]:
    return (midnight(stamp) - timedelta(days=1),)


def daily(stamp: datetime) -> tuple[datetime, ...]:
    return (midnight(stamp),)


def flux_window(stamp: datetime) -> tuple[datetime, ...]:
    return tuple(midnight(stamp) + timedelta(days=i) for i in range(-40, 41))


def ap_bins(stamp: datetime) -> tuple[datetime, ...]:
    start = midnight(stamp) + timedelta(hours=stamp.hour // 3 * 3)
    return tuple(start - timedelta(hours=3 * i) for i in range(20))


# ``storm_interp`` is the storm-time ap history with the driver time axis blended
# between published samples instead of held until the next boundary. It is the only
# option that pairs a geomagnetic mode with a driver time mapping, so it is declared
# as one value here rather than as a second, model-independent switch.
STORM_ACTIVITY = frozenset({"storm", "storm_interp"})


MSIS_REQUIREMENTS = (
    DriverRequirement("F10.7", "sfu", "Previous day's observed F10.7", flux_day, 1, 400),
    DriverRequirement("F10.7_81d", "sfu", "Observed flux, centered on request day", daily, 1, 400),
    DriverRequirement("Ap", "index", "Daily Ap at request day", daily, 0, 400),
    DriverRequirement(
        "ap_history",
        "index",
        "Current and prior 3 h bins through 57 h",
        ap_bins,
        0,
        400,
        width=6,
        tag_count=20,
        # 平静参考按稳定的平均活动水平处理：6 个历史分量统一取日 Ap 常数，
        # 不再单独索取六个 3 h 值。实际观测的暴时历史仍由 Automatic/Database
        # 逐 bin 提供，本声明只作用于合成参考运行。
        quiet_reference_from="Ap",
    ),
)
SPECIES = {
    "N2": pymsis.Variable.N2,
    "O2": pymsis.Variable.O2,
    "O": pymsis.Variable.O,
    "He": pymsis.Variable.HE,
    "H": pymsis.Variable.H,
    "Ar": pymsis.Variable.AR,
    "N": pymsis.Variable.N,
    "anomalous_O": pymsis.Variable.ANOMALOUS_O,
    "NO": pymsis.Variable.NO,
}


def use_storm_history(request: SimulationRequest) -> bool:
    return request.model_options.get("geomagnetic_activity", "storm") in STORM_ACTIVITY


def numpy_dates(times: TimeArray) -> np.ndarray[tuple[int], np.dtype[np.datetime64]]:
    return np.array(
        [stamp.replace(tzinfo=None) for stamp in cast(list[datetime], times.ravel().tolist())],
        dtype="datetime64[us]",
    )


class Nrlmsis21:
    def get_metadata(self) -> ModelMetadata:
        return self._metadata

    @cached_property
    def _metadata(self) -> ModelMetadata:
        return ModelMetadata(
            "nrlmsis21",
            "NRLMSIS 2.1",
            "2.1",
            "pymsis",
            "https://github.com/SWxTREC/pymsis/tree/v0.13.0",
            "https://doi.org/10.1029/2022JA030896",
            (0, 1000),
            MSIS_REQUIREMENTS[:3],
            frozenset(DriverMode),
            optional_drivers=MSIS_REQUIREMENTS[3:],
            available_outputs=("density", "temperature", *SPECIES),
            license_status="本机非商业学术研究：NRL 原版许可明确，pymsis 修改版轮子待核查",
            validation_status="NRL Fortran daily-Ap and storm-time references verified",
            package_version=version("pymsis"),
            native_automatic_supported=True,
            database_sync_source="gfz",
            driver_provider="pymsis / DuckDB GFZ Fobs, Ap, ap / manual",
            driver_interpolations=(DriverInterpolation.STEP, DriverInterpolation.LINEAR),
            model_options={
                "geomagnetic_activity": ("daily", "storm", "storm_interp"),
                "time_sampling": ("strict", "previous_second"),
            },
            orbit_supported=True,
            orbit_disabled_reason="",
            option_modes={"geomagnetic_activity": ("automatic", "database")},
            orbit_model_options={"time_sampling": "previous_second"},
            orbit_driver_cadence_s=10800,
            orbit_warnings=(
                "MSIS 模型时间取当前 UTC 整秒（向下取整，时间差小于 1 秒）；"
                "位置、高度与驱动仍按实际阶段取值",
            ),
        )

    def validate_inputs(
        self, request: SimulationRequest, drivers: ResolvedDrivers
    ) -> ValidationReport:
        geometry = validate_altitude(request, self.get_metadata())
        if not geometry.allowed:
            return geometry
        explicit = request.model_options.get("geomagnetic_activity")
        history_available = "ap_history" in drivers.values
        if explicit == "daily" and history_available:
            return ValidationReport(("NRLMSIS daily mode accepts daily Ap only",))
        if (
            explicit == "storm_interp"
            and request.driver_interpolation != DriverInterpolation.LINEAR
        ):
            return ValidationReport(
                ("NRLMSIS storm_interp requires linear driver time interpolation",)
            )
        needs_history = explicit in STORM_ACTIVITY or (
            request.driver_mode != DriverMode.MANUAL and use_storm_history(request)
        )
        if needs_history and not history_available:
            return ValidationReport(("NRLMSIS storm mode requires 20 contiguous ap bins",))
        if request.model_options.get("time_sampling", "strict") != "previous_second" and any(
            stamp.microsecond for stamp in cast(list[datetime], request.time_utc.ravel().tolist())
        ):
            return ValidationReport(("pymsis 0.13.0 requires whole-second UTC timestamps",))
        return ValidationReport()

    def calculate(self, request: SimulationRequest, drivers: ResolvedDrivers) -> DensityField:
        dates = numpy_dates(request.time_utc)
        time_sampling = request.model_options.get("time_sampling", "strict")
        time_metadata: dict[str, object] = {}
        # Only the native model clock is quantized. Driver resolution, coordinate
        # conversion and the saved request continue to use the actual stage UTC.
        if time_sampling == "previous_second":
            dates = dates.astype("datetime64[s]")
            time_metadata["model_time"] = {
                "time_sampling": time_sampling,
                "effective_time_utc": [
                    stamp.isoformat() + "+00:00" for stamp in cast(list[datetime], dates.tolist())
                ],
                "maximum_time_offset_s_exclusive": 1,
            }
        n = dates.size
        values = drivers.values
        history = values.get("ap_history")
        geomagnetic_activity = 1 if history is None else -1
        # pymsis requires seven columns even when the native daily-Ap switch ignores columns 1–6.
        # The wrapper rejects nonfinite values in ignored positions. Follow its
        # Fortran reference tests by serializing daily Ap into those positions.
        ap = np.repeat(values["Ap"].reshape(n, 1), 7, axis=1)
        if history is not None:
            ap[:, 1:] = history.reshape(n, 6)
        result = np.empty((n, len(pymsis.Variable)), dtype=np.float64)
        for start in range(0, n, request.chunk_size):
            part = slice(start, start + request.chunk_size)
            raw = pymsis.calculate(
                dates[part],
                request.longitude_deg.ravel()[part],
                request.latitude_deg.ravel()[part],
                request.altitude_km.ravel()[part],
                f107s=values["F10.7"].ravel()[part],
                f107as=values["F10.7_81d"].ravel()[part],
                aps=ap[part],
                version="2.1",
                geomagnetic_activity=geomagnetic_activity,
            )
            if raw.shape != result[part].shape:
                raise ModelError(f"Unexpected pymsis output shape: {raw.shape}")
            result[part] = raw
        density = result[:, pymsis.Variable.MASS_DENSITY]
        if np.any((density < 1e-25) | (density > 10)):
            raise ModelError("NRLMSIS density lies outside the engine sanity bounds in kg/m³")
        return DensityField(
            request,
            "2.1",
            density.reshape(request.shape),
            result[:, pymsis.Variable.TEMPERATURE].reshape(request.shape),
            {
                species: result[:, column].reshape(request.shape)
                for species, column in SPECIES.items()
            },
            calculation_metadata={
                "geomagnetic_activity": geomagnetic_activity,
                "coordinate_system": "WGS84 geodetic latitude/longitude, geometric altitude km",
                "backend": "NRLMSIS 2.1 Fortran via pymsis",
                "model_source_release": "NRL NRLMSIS 2.1, April 2022",
                **time_metadata,
            },
        )
