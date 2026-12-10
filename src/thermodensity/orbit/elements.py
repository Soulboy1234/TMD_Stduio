"""Osculating elements; right-handed active rotations of column vectors."""

from dataclasses import dataclass
from math import atan2, cos, degrees, pi, sin, sqrt

import numpy as np

from thermodensity.core.schemas import FloatArray
from thermodensity.orbit.constants import MU

SINGULARITY = 1e-10


@dataclass(frozen=True)
class Elements:
    semimajor_axis_m: float
    eccentricity: float
    inclination_deg: float
    raan_deg: float | None
    argument_periapsis_deg: float | None
    true_anomaly_deg: float | None
    argument_latitude_deg: float | None = None
    longitude_periapsis_deg: float | None = None
    true_longitude_deg: float | None = None
    undefined_reason: str | None = None


def elements_to_state(
    a: float, e: float, i: float, raan: float, argp: float, nu: float
) -> FloatArray:
    """Angles are degrees, a is metres. Only bound elliptic orbits are supported."""
    if not np.all(np.isfinite([a, e, i, raan, argp, nu])) or not (
        a > 0 and 0 <= e < 1 and 0 <= i <= 180
    ):
        raise ValueError("elements: require finite a>0, 0≤e<1 and 0≤i≤180 degrees")
    i, raan, argp, nu = np.deg2rad([i, raan, argp, nu])
    p = a * (1 - e * e)
    cp, sp, co, so, ci, si = cos(argp), sin(argp), cos(raan), sin(raan), cos(i), sin(i)
    q = np.array(
        [
            [co * cp - so * sp * ci, -co * sp - so * cp * ci, so * si],
            [so * cp + co * sp * ci, -so * sp + co * cp * ci, -co * si],
            [sp * si, cp * si, ci],
        ]
    )
    r = p / (1 + e * cos(nu)) * np.array([cos(nu), sin(nu), 0])
    v = sqrt(MU / p) * np.array([-sin(nu), e + cos(nu), 0])
    return np.concatenate((q @ r, q @ v))


def state_to_elements(state: FloatArray) -> Elements:
    if state.shape != (6,) or not np.all(np.isfinite(state)):
        raise ValueError("state: require six finite components")
    r, v = state[:3], state[3:]
    radius = float(np.linalg.norm(r))
    h = np.cross(r, v)
    hn = float(np.linalg.norm(h))
    if radius <= 0 or hn <= SINGULARITY * radius * max(float(np.linalg.norm(v)), 1):
        raise ValueError("state: zero radius or degenerate angular momentum")
    energy = float(v @ v / 2 - MU / radius)
    ev = np.cross(v, h) / MU - r / radius
    e = float(np.linalg.norm(ev))
    if energy >= 0 or e >= 1:
        raise ValueError("state: only bound elliptic orbits are supported")
    a = -MU / (2 * energy)
    normal = h / hn
    # acos(hz/|h|) loses the transverse component near 0° and 180°.
    inc = atan2(float(np.linalg.norm(normal[:2])), float(normal[2]))
    node = np.cross([0, 0, 1], normal)
    nn = float(np.linalg.norm(node))

    def angle(x: FloatArray, y: FloatArray) -> float:
        return degrees(atan2(float(normal @ np.cross(x, y)), float(x @ y))) % 360

    equatorial, circular = nn < SINGULARITY, e < SINGULARITY
    raan = degrees(atan2(node[1], node[0])) % 360 if not equatorial else None
    if not circular and not equatorial:
        return Elements(a, e, degrees(inc), raan, angle(node, ev), angle(ev, r))
    if circular and not equatorial:
        return Elements(
            a,
            e,
            degrees(inc),
            raan,
            None,
            None,
            argument_latitude_deg=angle(node, r),
            undefined_reason="circular: periapsis undefined",
        )
    # Longitudes follow the direction of motion from +x, including retrograde equatorial orbits.
    x = np.array([1.0, 0.0, 0.0])
    if not circular:
        return Elements(
            a,
            e,
            degrees(inc),
            None,
            None,
            angle(ev, r),
            longitude_periapsis_deg=angle(x, ev),
            undefined_reason="equatorial: ascending node undefined",
        )
    return Elements(
        a,
        e,
        degrees(inc),
        None,
        None,
        None,
        true_longitude_deg=angle(x, r),
        undefined_reason="circular equatorial: node and periapsis undefined",
    )


def period(a: float) -> float:
    return 2 * pi * sqrt(a**3 / MU)
