"""Inspect accepted-step dense output for brief altitude boundary excursions."""

from collections.abc import Callable

import numpy as np
from scipy.optimize import minimize_scalar

from thermodensity.core.schemas import FloatArray
from thermodensity.orbit.constants import EARTH_RADIUS_M
from thermodensity.orbit.frames import EarthOrientation, geodetic, rotation
from thermodensity.orbit.time_system import OrbitClock


def safe_endpoint(
    dense: Callable[[float], FloatArray],
    start: float,
    end: float,
    lower: float,
    upper: float,
    clock: OrbitClock,
    eop: EarthOrientation,
) -> tuple[float, str | None]:
    """No density calls. Geocentric-radius bounds avoid most expensive frame work.

    LEO intervals are limited by the adaptive solver to at most 600 s. Both lower
    and upper interior extrema are checked, including a dip with safe endpoints.
    A detected crossing returns the last valid side of a <=0.1 ms bracket.
    """

    def height(time: float) -> float:
        return geodetic(rotation(clock.at(time), eop) @ dense(time)[:3])[2]

    crossings: list[tuple[float, str]] = []
    endpoint_radii = [float(np.linalg.norm(dense(time)[:3])) for time in (start, end)]
    for sign, boundary in ((1.0, lower), (-1.0, upper)):
        radius = minimize_scalar(
            lambda t, direction=sign: direction * float(np.linalg.norm(dense(t)[:3])),
            bounds=(start, end),
            method="bounded",
            options={"xatol": 1e-4},
        )
        r = sign * min(float(radius.fun), *(sign * r for r in endpoint_radii))
        # Distance to the WGS84 ellipsoid is bounded by its circumscribed/inscribed spheres.
        if sign > 0 and r - EARTH_RADIUS_M >= lower:
            continue
        if sign < 0 and r - 6356752.31424518 <= upper:
            continue
        extreme = minimize_scalar(
            lambda t, direction=sign, limit=boundary: direction * (height(t) - limit),
            bounds=(start, end),
            method="bounded",
            options={"xatol": 1e-4},
        )
        candidates = [
            (float(extreme.x), float(extreme.fun)),
            (end, sign * (height(end) - boundary)),
        ]
        invalid = [(time, value) for time, value in candidates if value < 0]
        if not invalid:
            continue
        left, right = start, min(time for time, _ in invalid)
        while right - left > 1e-4:
            middle = (left + right) / 2
            if sign * (height(middle) - boundary) >= 0:
                left = middle
            else:
                right = middle
        crossings.append(
            (
                left,
                ("lower_altitude" if sign > 0 else "model_upper_altitude")
                + "; dense first crossing bracket <0.0001 s",
            )
        )
    # Boundary type must not take priority over chronology.
    return min(crossings, key=lambda crossing: crossing[0]) if crossings else (end, None)
