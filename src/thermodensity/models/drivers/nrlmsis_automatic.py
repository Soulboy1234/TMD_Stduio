"""Resolve through pymsis and corroborate its values against the documented CSV cache."""

import csv
import warnings
from collections.abc import Mapping
from datetime import UTC, datetime
from functools import lru_cache
from hashlib import sha256
from io import StringIO
from os import environ
from pathlib import Path
from threading import Lock
from typing import cast

import numpy as np
import pymsis
from numpy.typing import NDArray
from pymsis import utils

from thermodensity.core.exceptions import DriverError
from thermodensity.core.operation import checkpoint, report_operation
from thermodensity.core.schemas import (
    DriverInterpolation,
    ProvenanceStatus,
    SimulationRequest,
    SourceRecord,
)
from thermodensity.models.base import ModelMetadata, ResolvedDrivers
from thermodensity.models.drivers.interpolation import (
    BIN,
    DAY,
    bin_fraction,
    blend,
    day_fraction,
)
from thermodensity.models.drivers.nrlmsis_database import history_columns
from thermodensity.models.drivers.timed import resolve_timed
from thermodensity.models.nrlmsis21 import (
    ap_bins,
    flux_day,
    flux_window,
    midnight,
    numpy_dates,
    use_storm_history,
)

CELESTRAK_URL = "https://celestrak.org/SpaceData/SW-All.csv"
# pymsis derives its blend fraction from the elapsed hour count since 1957 held in
# float64, so its interpolated value differs from exact UTC arithmetic by up to a few
# 1e-9 over a 400 sfu / 400 ap span. Accept that arithmetic noise; a wrong sample,
# column or mode differs by order 1 or more, so the check still bites.
BLEND_TOLERANCE = 1e-6
_native_lock = Lock()


@lru_cache(maxsize=2)
def _read_cache(
    path: Path,
    identity: tuple[int, int, int],
) -> tuple[str, Mapping[datetime, dict[str, str]]]:
    if _identity(path) != identity:
        raise DriverError("pymsis driver file changed during resolution; retry")
    content = path.read_bytes()
    if _identity(path) != identity:
        raise DriverError("pymsis driver file changed during resolution; retry")
    rows: dict[datetime, dict[str, str]] = {}
    for row in csv.DictReader(StringIO(content.decode("ascii"))):
        if row["F10.7_DATA_TYPE"] == "PRM":
            continue
        time = datetime.fromisoformat(row["DATE"]).replace(tzinfo=UTC)
        if time in rows:
            raise DriverError(f"Duplicate UTC date in pymsis driver file: {time.date()}")
        rows[time] = row
    return sha256(content).hexdigest(), rows


def _identity(path: Path) -> tuple[int, int, int]:
    stat = path.stat()
    return stat.st_ino, stat.st_size, stat.st_mtime_ns


def _successor(
    rows: Mapping[datetime, dict[str, str]],
    tag: datetime,
    field: str,
    *,
    minimum: int = 0,
    maximum: float = 400,
) -> float:
    """Require a real right endpoint whenever its interpolation weight is nonzero."""
    try:
        value = float(rows[midnight(tag)][field])
    except (KeyError, ValueError, TypeError) as error:
        raise DriverError(f"Missing native {field} successor at {tag.isoformat()}") from error
    if not np.isfinite(value) or not minimum <= value <= maximum:
        raise DriverError(f"Invalid native {field} successor at {tag.isoformat()}")
    return value


class NrlmsisAutomaticProvider:
    def resolve(self, request: SimulationRequest, metadata: ModelMetadata) -> ResolvedDrivers:
        times = sorted(set(cast(list[datetime], request.time_utc.ravel().tolist())))
        dates = numpy_dates(np.asarray(times, dtype=object))
        custom = environ.get("PYMSIS_SPACE_WEATHER_FILE")
        path = Path(custom) if custom else Path(pymsis.__file__).parent / "SW-All.csv"
        path = path.resolve()
        try:
            with _native_lock, warnings.catch_warnings(record=True) as notices:
                warnings.simplefilter("always")
                checkpoint()
                report_operation("Automatic · pymsis 检查 CelesTrak 驱动文件")
                before = _identity(path) if path.is_file() else None
                flux, average, ap = utils.get_f107_ap(dates, interpolate=False)
                blended = (
                    utils.get_f107_ap(dates, interpolate=True)
                    if request.driver_interpolation == DriverInterpolation.LINEAR
                    else None
                )
                checkpoint()
                current = _identity(path)
                digest, rows = _read_cache(path, current)
                should_report = "读入本地文件" if current == before else "数据文件已更新"
                report_operation(f"Automatic · pymsis {should_report}")
            return self._corroborate(
                request,
                metadata,
                times,
                flux,
                average,
                ap,
                blended,
                rows,
                path,
                digest,
                url=None if custom else CELESTRAK_URL,
                native_flagged=any(
                    "either interpolated or predicted" in str(item.message) for item in notices
                ),
            )
        except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
            raise DriverError(f"NRLMSIS automatic drivers unavailable: {error}") from error

    @staticmethod
    def _corroborate(
        request: SimulationRequest,
        metadata: ModelMetadata,
        times: list[datetime],
        flux: NDArray[np.float64],
        average: NDArray[np.float64],
        ap: NDArray[np.float64],
        blended: tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]] | None,
        rows: Mapping[datetime, dict[str, str]],
        path: Path,
        digest: str,
        *,
        url: str | None,
        native_flagged: bool,
    ) -> ResolvedDrivers:
        storm = use_storm_history(request)
        names = ("F10.7", "F10.7_81d", "Ap") + (("ap_history",) if storm else ())
        samples: dict[str, dict[datetime, float | tuple[float, ...]]] = {name: {} for name in names}
        tags: dict[str, set[datetime]] = {name: set() for name in samples}
        substituted: set[datetime] = set()
        for index, time in enumerate(times):
            day = midnight(time)
            previous = flux_day(time)[0]
            raw = float(rows[previous]["F10.7_OBS"])
            if not np.isfinite(raw) or raw <= 0:
                raise DriverError(
                    f"Rejected native F10.7 substitution on {previous.date()}: no observed flux"
                )
            centered = float(rows[day]["F10.7_OBS_CENTER81"])
            daily_ap = float(rows[day]["AP_AVG"])
            driver_flux = raw
            if raw > 400:
                # pymsis 0.13.0 replaces a radio-burst observation above 400 sfu with that
                # day's published centered 81-day mean and flags it INT. Accept only that
                # documented observation-derived replacement; it is not a gap fill, so it
                # is recorded as substituted instead of interpolated.
                replacement = float(rows[previous]["F10.7_OBS_CENTER81"])
                if not np.isclose(flux[index], replacement, rtol=0, atol=1e-10):
                    raise DriverError(
                        f"Native F10.7 substitution disagrees with the cache at {previous.date()}"
                    )
                substituted.add(previous)
                driver_flux = replacement
            expected: tuple[float, ...] = (driver_flux, centered, daily_ap)
            actual = (flux[index], average[index], ap[index, 0])
            if storm:
                bins = ap_bins(time)
                history = [float(rows[midnight(tag)][f"AP{tag.hour // 3 + 1}"]) for tag in bins]
                if any(not 0 <= value <= 400 for value in history):
                    raise DriverError(
                        f"Invalid or missing native ap history for {time.isoformat()}"
                    )
                historical = history_columns(history)
                expected = (*expected, *historical)
                actual = (*actual, *ap[index, 1:])
                samples["ap_history"][time] = historical
                tags["ap_history"].update(bins)
            if not np.allclose(actual, expected, rtol=0, atol=1e-10):
                raise DriverError(
                    f"Native drivers disagree with exact UTC rows at {time.isoformat()}"
                )
            samples["F10.7"][time] = driver_flux
            samples["F10.7_81d"][time] = centered
            samples["Ap"][time] = daily_ap
            tags["F10.7"].add(previous)
            tags["F10.7_81d"].update(flux_window(time))
            tags["Ap"].add(day)
            if blended is not None:
                fraction = day_fraction(time)
                expected_linear = (driver_flux, centered, daily_ap)
                if fraction:
                    # pymsis may clip at the end of SW-All.csv. Even matching
                    # numeric output is insufficient evidence of both nodes.
                    if not (
                        1 <= driver_flux <= 400 and 1 <= centered <= 400 and 0 <= daily_ap <= 400
                    ):
                        raise DriverError(f"Invalid native daily samples at {day.isoformat()}")
                    next_flux_tag = previous + DAY
                    next_flux = _successor(
                        rows, next_flux_tag, "F10.7_OBS", minimum=1, maximum=np.inf
                    )
                    if next_flux > 400:
                        next_flux = _successor(rows, next_flux_tag, "F10.7_OBS_CENTER81", minimum=1)
                        substituted.add(next_flux_tag)
                    next_center = _successor(rows, day + DAY, "F10.7_OBS_CENTER81", minimum=1)
                    next_ap = _successor(rows, day + DAY, "AP_AVG")
                    expected_linear = (
                        blend(driver_flux, next_flux, fraction),
                        blend(centered, next_center, fraction),
                        blend(daily_ap, next_ap, fraction),
                    )
                    tags["F10.7"].add(next_flux_tag)
                    tags["F10.7_81d"].update(flux_window(day + DAY))
                    tags["Ap"].add(day + DAY)
                actual_linear = (blended[0][index], blended[1][index], blended[2][index, 0])
                if not np.allclose(actual_linear, expected_linear, rtol=0, atol=BLEND_TOLERANCE):
                    raise DriverError(
                        f"Native linear drivers disagree with the cache at {time.isoformat()}"
                    )
                samples["F10.7"][time] = float(blended[0][index])
                samples["F10.7_81d"][time] = float(blended[1][index])
                samples["Ap"][time] = float(blended[2][index, 0])
                if storm:
                    step = bin_fraction(time)
                    bins = ap_bins(time)
                    expected_history = historical
                    if step:
                        following = [tag + BIN for tag in bins]
                        expected_history = history_columns(
                            [
                                blend(value, _successor(rows, tag, f"AP{tag.hour // 3 + 1}"), step)
                                for value, tag in zip(history, following, strict=True)
                            ]
                        )
                        tags["ap_history"].update(following)
                    if not np.allclose(
                        blended[2][index, 1:], expected_history, rtol=0, atol=BLEND_TOLERANCE
                    ):
                        raise DriverError(
                            "Native linear ap history disagrees with the cache at "
                            f"{time.isoformat()}"
                        )
                    samples["ap_history"][time] = tuple(
                        float(value) for value in blended[2][index, 1:]
                    )
        # A published centered mean does not imply that all its contributing
        # daily rows are present in this CSV. Report only observed source tags.
        tags["F10.7_81d"].intersection_update(rows)
        sources = {}
        for name, stamps in tags.items():
            codes = {rows.get(midnight(tag), {}).get("F10.7_DATA_TYPE") for tag in stamps}
            radio_burst = name == "F10.7" and bool(substituted)
            if name.startswith("F10.7") and "INT" in codes:
                interpolation = "filled"
            elif radio_burst:
                interpolation = "substituted"
            elif blended is not None:
                interpolation = "time_linear"
            else:
                interpolation = "unknown"
            if (
                name == "F10.7"
                and native_flagged
                and not codes & {"INT", "PRD"}
                and not substituted
            ):
                raise DriverError("Native data quality warning is inconsistent with the cache")
            prediction = "predicted" if "PRD" in codes else "unknown"
            flags = ("unknown", *sorted(code for code in codes if code))
            if radio_burst:
                flags = (*flags, "substituted")
            sources[name] = (
                SourceRecord(
                    "celestrak" if url else "user CSV",
                    "SW-All.csv",
                    url,
                    str(path),
                    file_hash=digest,
                    quality_flags=flags,
                    interpolation_status=interpolation,
                    prediction_status=prediction,
                    source_time_tags=tuple(sorted(stamps)),
                ),
            )
        methods = {
            "F10.7_81d": "published F10.7_OBS_CENTER81; contributing quality is partial",
            "ap_history": (
                "native 3 h samples and history means"
                if blended is not None
                else "native pymsis noninterpolated 3 h sampling and history means"
            ),
        }
        if substituted:
            methods["F10.7"] = (
                "previous-day observed; >400 sfu radio-burst observations use the published "
                "F10.7_OBS_CENTER81 replacement recorded as substituted"
            )
        if blended is not None:
            methods["F10.7"] = methods.get("F10.7", "published previous-day observed F10.7")
            methods["Ap"] = "published daily Ap"
            methods = {
                name: f"linear time interpolation between the two bracketing samples; {text}"
                for name, text in methods.items()
            }
        return resolve_timed(
            request,
            metadata,
            "pymsis-native",
            samples,
            sources,
            methods,
            ProvenanceStatus.PARTIAL,
        )
