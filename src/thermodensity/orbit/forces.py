"""Accelerations in SI. J2 is evaluated in ITRS and rotated back by the caller."""

import numpy as np

from thermodensity.core.schemas import FloatArray
from thermodensity.orbit.constants import EARTH_RADIUS_M, J2, MU


def gravity(position: FloatArray) -> FloatArray:
    return np.asarray(-MU * position / float(np.linalg.norm(position)) ** 3, dtype=float)


def j2(position: FloatArray) -> FloatArray:
    r = float(np.linalg.norm(position))
    q = 5 * (position[2] / r) ** 2
    return np.asarray(
        1.5 * J2 * MU * EARTH_RADIUS_M**2 / r**5 * position * np.array([q - 1, q - 1, q - 3]),
        dtype=float,
    )


def drag(density: float, k: float, relative_velocity: FloatArray) -> FloatArray:
    if not np.isfinite(density) or density < 0 or not np.isfinite(k) or k < 0:
        raise ValueError("drag: invalid density or Cd A/m")
    return -0.5 * density * k * np.linalg.norm(relative_velocity) * relative_velocity
