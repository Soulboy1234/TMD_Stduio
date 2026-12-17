"""JB2008 adapter for explicit solar and storm drivers."""

import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from importlib import util
from importlib.metadata import PackageNotFoundError, version
from threading import Lock
from typing import cast

import erfa
import numpy as np

from thermodensity.core.exceptions import ModelError
from thermodensity.core.schemas import DensityField, DriverMode, FloatArray, SimulationRequest
from thermodensity.models.base import (
    DriverRequirement,
    ModelMetadata,
    ModelStatus,
    ResolvedDrivers,
    ValidationReport,
    validate_altitude,
)
from thermodensity.models.nrlmsis21 import midnight

DAY = timedelta(days=1)
MJD_EPOCH = datetime(1858, 11, 17, tzinfo=UTC)
_EPOCH_MIN = datetime(1950, 1, 1, tzinfo=UTC)
_EPOCH_MAX = datetime(2051, 1, 1, tzinfo=UTC)
_IMPORT_LOCK = Lock()
_REPAIR = "请按项目锁文件恢复依赖并重启应用。"
LATITUDE_CONVENTIONS = ("geodetic", "geocentric")
LATITUDE_WARNING = (
    "JB2008 内核纬度标定口径待核实。默认直传 WGS84 大地纬度，地心纬度仅供敏感性分析。"
)


def _lag(stamp: datetime, days: int) -> tuple[datetime, ...]:
    return (midnight(stamp) - days * DAY,)


def _f10_s10(stamp: datetime) -> tuple[datetime, ...]:
    return _lag(stamp, 1)


def _m10(stamp: datetime) -> tuple[datetime, ...]:
    return _lag(stamp, 2)


def _y10(stamp: datetime) -> tuple[datetime, ...]:
    return _lag(stamp, 5)


def dtc_at_request(stamp: datetime) -> tuple[datetime, ...]:
    return (stamp,)


JB_REQUIREMENTS = (
    *(
        DriverRequirement(parameter + suffix, "sfu", description, tags, 40, 400)
        for parameter, description, tags in (
            ("F10.7", "F10, one-day lag", _f10_s10),
            ("S10.7", "S10, one-day lag", _f10_s10),
            ("M10.7", "M10, two-day lag", _m10),
            ("Y10.7", "Y10, five-day lag", _y10),
        )
        for suffix in ("", "_81d")
    ),
    DriverRequirement(
        "dTc", "K", "SET storm temperature correction at request UTC", dtc_at_request, 0, 2000
    ),
)


def _backend_status() -> tuple[str | None, str | None]:
    """Discover top-level modules without initializing pyatmos, IERS or Numba."""
    try:
        installed = version("pyatmos")
    except PackageNotFoundError:
        return None, f"未找到 pyatmos 安装元数据。{_REPAIR}"
    if util.find_spec("pyatmos") is None:
        return installed, f"未找到 pyatmos 模块。{_REPAIR}"
    # 1.2.7 eagerly imports coesa76 and MSISE, even for the JB2008 submodule.
    # Probe the required module itself, not an inferred setuptools version cutoff.
    if installed == "1.2.7" and util.find_spec("pkg_resources") is None:
        return installed, f"pyatmos {installed} 缺少 pkg_resources（setuptools）。{_REPAIR}"
    return installed, None


@lru_cache(maxsize=1)
def _load_kernel() -> Callable[..., tuple[FloatArray, float]]:
    # Upstream offers this switch to suppress unrelated IERS downloads at package import.
    with _IMPORT_LOCK:
        previous = os.environ.get("ENABLE_IERS_LOAD")
        os.environ["ENABLE_IERS_LOAD"] = "false"
        try:
            from pyatmos.jb2008.JB2008_subfunc import JB2008
        except ImportError as error:
            dependency = error.name or "pyatmos"
            raise ModelError(f"JB2008 无法导入 {dependency}。{_REPAIR}") from error
        finally:
            if previous is None:
                os.environ.pop("ENABLE_IERS_LOAD", None)
            else:
                os.environ["ENABLE_IERS_LOAD"] = previous
    return cast(Callable[..., tuple[FloatArray, float]], JB2008)


def _geometry(stamp: datetime) -> tuple[float, float, tuple[float, float], float]:
    mjd = (stamp - MJD_EPOCH) / DAY
    year_day = (stamp - datetime(stamp.year, 1, 1, tzinfo=UTC)) / DAY + 1
    # Low-precision solar coordinates of date, Astronomical Almanac (C24).
    # Both angles and the sidereal longitude use the mean equator of date.
    days = mjd - 51544.5
    anomaly = np.deg2rad((357.528 + 0.9856003 * days) % 360)
    ecliptic = np.deg2rad(
        (280.460 + 0.9856474 * days + 1.915 * np.sin(anomaly) + 0.020 * np.sin(2 * anomaly)) % 360
    )
    tilt = np.deg2rad(23.439 - 0.0000004 * days)
    right_ascension = np.arctan2(np.cos(tilt) * np.sin(ecliptic), np.cos(ecliptic)) % (2 * np.pi)
    declination = np.arcsin(np.sin(tilt) * np.sin(ecliptic))
    # Match the civil-time approximation used by the SET driver. ERFA expects UT1.
    sidereal = erfa.gmst82(2400000.5, mjd)
    return mjd, year_day, (float(right_ascension), float(declination)), float(sidereal)


class Jb2008:
    def get_metadata(self) -> ModelMetadata:
        installed, reason = _backend_status()
        return ModelMetadata(
            "jb2008",
            "JB2008",
            "2008",
            "pyatmos",
            "https://github.com/lcx366/ATMOS",
            "https://doi.org/10.2514/6.2008-6438",
            (90, 2500),
            JB_REQUIREMENTS,
            frozenset(DriverMode),
            available_outputs=("density", "temperature", "exospheric_temperature"),
            license_status="本机非商业学术研究：Bowman 源码移植及其使用 SET 历史驱动的依据待核查",
            validation_status=reason or "Orekit point and SET grid references checked",
            status=ModelStatus.UNAVAILABLE if reason else ModelStatus.EXPERIMENTAL,
            package_version=installed,
            native_automatic_supported=reason is None,
            driver_provider="SET snapshots / DuckDB SET observations / manual",
            model_options={"latitude_convention": LATITUDE_CONVENTIONS},
            orbit_model_options={"latitude_convention": LATITUDE_CONVENTIONS[0]},
            orbit_warnings=(LATITUDE_WARNING,),
            orbit_supported=reason is None,
            orbit_disabled_reason=reason or "",
            orbit_driver_cadence_s=3600,
            orbit_linear_drivers=("dTc",),
            orbit_integer_drivers=("dTc",),
        )

    def validate_inputs(
        self, request: SimulationRequest, drivers: ResolvedDrivers
    ) -> ValidationReport:
        geometry = validate_altitude(request, self.get_metadata())
        if not geometry.allowed:
            return geometry
        if not all(
            _EPOCH_MIN <= stamp < _EPOCH_MAX
            for stamp in cast(list[datetime], request.time_utc.ravel().tolist())
        ):
            return ValidationReport(("JB2008 solar geometry supports UTC years 1950–2050",))
        if request.driver_mode == DriverMode.MANUAL and np.any(
            drivers.values["dTc"] != np.rint(drivers.values["dTc"])
        ):
            return ValidationReport(
                ("Manual JB2008 dTc must be an integer K; check the selected source hour",)
            )
        if (
            request.model_options.get("latitude_convention", LATITUDE_CONVENTIONS[0])
            not in LATITUDE_CONVENTIONS
        ):
            return ValidationReport(("JB2008: unsupported latitude_convention",))
        return ValidationReport(warnings=(LATITUDE_WARNING,))

    def calculate(self, request: SimulationRequest, drivers: ResolvedDrivers) -> DensityField:
        times = cast(list[datetime], request.time_utc.ravel().tolist())
        geometry = {time: _geometry(time) for time in set(times)}
        driver_columns = [drivers.values[item.name].ravel() for item in JB_REQUIREMENTS]
        latitudes = np.deg2rad(request.latitude_deg.ravel())
        longitudes = np.deg2rad(request.longitude_deg.ravel())
        altitudes = request.altitude_km.ravel()
        convention = request.model_options.get("latitude_convention", LATITUDE_CONVENTIONS[0])
        if convention == "geocentric":
            # Same physical point on the WGS84 normal. Only the angle changes:
            # the kernel height remains the original ellipsoidal height in km.
            xyz = erfa.gd2gc(1, longitudes, latitudes, altitudes * 1000.0)
            latitudes = np.arctan2(xyz[:, 2], np.hypot(xyz[:, 0], xyz[:, 1]))
        elif convention != "geodetic":
            raise ModelError("JB2008: unsupported latitude_convention")
        output = np.empty((len(times), 3), dtype=float)
        kernel = _load_kernel()
        for start in range(0, len(times), request.chunk_size):
            for i in range(start, min(start + request.chunk_size, len(times))):
                mjd, year_day, sun, sidereal = geometry[times[i]]
                location = ((sidereal + longitudes[i]) % (2 * np.pi), latitudes[i], altitudes[i])
                temp, density = kernel(
                    mjd, year_day, sun, location, *(column[i] for column in driver_columns)
                )
                output[i] = (density, temp[1], temp[0])
        if np.any((output[:, 0] < 1e-25) | (output[:, 0] > 1e-3)):
            raise ModelError("JB2008 density lies outside the engine sanity bounds in kg/m³")
        return DensityField(
            request,
            "2008",
            output[:, 0].reshape(request.shape),
            output[:, 1].reshape(request.shape),
            exospheric_temperature_k=output[:, 2].reshape(request.shape),
            calculation_metadata={
                "backend": "pyatmos JB2008 numerical kernel",
                "solar_geometry": "Almanac C24 mean equator of date; ERFA GMST82, UTC as UT1",
                "coordinate_system": "WGS84 geodetic latitude/longitude, geometric altitude km",
                "kernel_latitude": convention,
                "kernel_altitude": "WGS84 ellipsoidal height km",
                "erfa_version": version("pyerfa"),
            },
        )
