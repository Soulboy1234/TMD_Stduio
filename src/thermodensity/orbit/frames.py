"""IAU 2006/2000A GCRS↔ITRS states and WGS84 geodetic coordinates via ERFA."""

from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import cos, sin

import erfa
import numpy as np

from thermodensity.core.schemas import FloatArray
from thermodensity.orbit.time_system import utc, utc_jd


@dataclass(frozen=True)
class EarthOrientation:
    """Frozen EOP samples; xp/yp in arcsec, DUT1 in seconds. No implicit zero EOP."""

    mode: str
    source: str
    samples: tuple[tuple[datetime, float, float, float], ...] = ()
    predicted: bool = False
    _epochs: tuple[datetime, ...] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        if self.mode not in {"iers", "simplified_zero"} or not self.source.strip():
            raise ValueError("eop: require iers or explicit simplified_zero and source")
        rows = tuple((utc(t), float(d), float(x), float(y)) for t, d, x, y in self.samples)
        if self.mode == "simplified_zero" and rows:
            raise ValueError("eop: simplified_zero cannot include ignored IERS samples")
        if self.mode == "iers" and len(rows) < 2:
            raise ValueError("eop: at least two IERS samples are required")
        if any(
            not np.all(np.isfinite(row[1:])) or abs(row[1]) > 1 or max(abs(row[2]), abs(row[3])) > 5
            for row in rows
        ):
            raise ValueError("eop: invalid DUT1 or polar motion")
        if any(a[0] >= b[0] for a, b in zip(rows, rows[1:], strict=False)):
            raise ValueError("eop: UTC samples must be strictly increasing")
        object.__setattr__(self, "samples", rows)
        object.__setattr__(self, "_epochs", tuple(row[0] for row in rows))

    def at(self, stamp: datetime) -> tuple[float, float, float]:
        if self.mode == "simplified_zero":
            return 0.0, 0.0, 0.0
        if not self.samples[0][0] <= stamp <= self.samples[-1][0]:
            raise ValueError(f"eop: missing coverage at {stamp.isoformat()}")
        index = min(max(bisect_right(self._epochs, stamp) - 1, 0), len(self._epochs) - 2)
        left, right = self.samples[index : index + 2]
        f = (stamp - left[0]) / (right[0] - left[0])
        values = np.array(left[1:]) + f * (np.array(right[1:]) - left[1:])
        return (
            float(values[0]),
            float(np.deg2rad(values[1] / 3600)),
            float(np.deg2rad(values[2] / 3600)),
        )


def rotation(stamp: datetime, eop: EarthOrientation) -> FloatArray:
    u, v = utc_jd(stamp)
    tt1, tt2 = erfa.taitt(*erfa.utctai(u, v))
    dut1, xp, yp = eop.at(stamp)
    ut1, ut2 = erfa.utcut1(u, v, dut1)
    return np.asarray(erfa.c2t06a(tt1, tt2, ut1, ut2, xp, yp), dtype=float)


def rotation_state(stamp: datetime, eop: EarthOrientation) -> tuple[FloatArray, FloatArray]:
    """Centred 0.5 s derivative. Coverage must include this half-second padding."""
    half = timedelta(seconds=0.5)
    matrix = rotation(stamp, eop)
    derivative = rotation(stamp + half, eop) - rotation(stamp - half, eop)
    return matrix, derivative


def to_itrs(state: FloatArray, stamp: datetime, eop: EarthOrientation) -> FloatArray:
    r, rd = rotation_state(stamp, eop)
    return np.concatenate((r @ state[:3], r @ state[3:] + rd @ state[:3]))


def to_gcrs(state: FloatArray, stamp: datetime, eop: EarthOrientation) -> FloatArray:
    r, rd = rotation_state(stamp, eop)
    position = r.T @ state[:3]
    return np.concatenate((position, r.T @ (state[3:] - rd @ position)))


def geodetic(position: FloatArray) -> tuple[float, float, float]:
    longitude, latitude, height = erfa.gc2gd(1, position)
    return float(np.rad2deg(longitude)), float(np.rad2deg(latitude)), float(height)


def geographic_state(
    longitude: float,
    latitude: float,
    altitude_m: float,
    speed_m_s: float,
    heading_deg: float,
    flight_path_deg: float,
    velocity_kind: str,
    stamp: datetime,
    eop: EarthOrientation,
) -> FloatArray:
    if not np.all(
        np.isfinite([longitude, latitude, altitude_m, speed_m_s, heading_deg, flight_path_deg])
    ):
        raise ValueError("geographic: require finite coordinates and velocity")
    if not (
        -180 <= longitude <= 180
        and -90 <= latitude <= 90
        and altitude_m >= 0
        and speed_m_s > 0
        and -90 <= flight_path_deg <= 90
    ):
        raise ValueError("geographic: coordinates, altitude or speed outside supported range")
    if abs(latitude) > 89.999999:
        raise ValueError("geographic: heading at a pole is ambiguous; use Cartesian state")
    lon, lat, chi, gamma = np.deg2rad([longitude, latitude, heading_deg, flight_path_deg])
    enu = np.array(
        [
            [-sin(lon), -sin(lat) * cos(lon), cos(lat) * cos(lon)],
            [cos(lon), -sin(lat) * sin(lon), cos(lat) * sin(lon)],
            [0, cos(lat), sin(lat)],
        ]
    )
    velocity = enu @ (
        speed_m_s * np.array([cos(gamma) * sin(chi), cos(gamma) * cos(chi), sin(gamma)])
    )
    position = np.asarray(erfa.gd2gc(1, lon, lat, altitude_m))
    if velocity_kind == "earth_relative":
        return to_gcrs(np.concatenate((position, velocity)), stamp, eop)
    if velocity_kind == "inertial_enu":
        r = rotation(stamp, eop)
        return np.concatenate((r.T @ position, r.T @ velocity))
    raise ValueError("velocity_kind: require earth_relative or inertial_enu")
