"""Static ICGEM field in ITRS. The returned acceleration includes degree zero."""

from hashlib import sha256
from io import StringIO
from math import atan2, hypot, pi

import numpy as np
from scipy.special import sph_legendre_p_all

from thermodensity.core.schemas import FloatArray

# Pinned ICGEM revision used in the local validation. No third-party data bundled.
EGM96_SHA256 = "5247a9e9c316dd2c8f8fd491d53be0e163cb5cb3676b021754240cc9e44cb43b"


class Harmonics:
    def __init__(self, c: FloatArray, s: FloatArray, mu: float, radius: float):
        self.mu, self.radius = mu, radius
        self.degree = len(c) - 1
        self.order = np.arange(len(c))
        # scipy includes the Condon–Shortley phase and complex normalization.
        scale = (-1.0) ** self.order * np.sqrt(np.where(self.order == 0, 4 * pi, 8 * pi))
        self.c = c * scale
        self.s = s * scale

    def acceleration(self, position: FloatArray) -> FloatArray:
        x, y, z = position
        h = hypot(x, y)
        r = hypot(h, z)
        theta = atan2(h, z)
        cl, sl = (x / h, y / h) if h else (1.0, 0.0)
        m = self.order
        n = m[:, None]
        p, dp = sph_legendre_p_all(self.degree, self.degree, theta, diff_n=1)[:, :, : len(m)]
        angle = m * atan2(y, x)
        co, si = np.cos(angle), np.sin(angle)
        factor = (self.radius / r) ** n
        q = factor * (self.c * co + self.s * si)
        radial = -np.sum((n + 1) * p * q)
        south = np.sum(dp * q)
        azimuth = factor * (self.s * co - self.c * si)
        if h / r < 1e-12:
            # At a pole only order one has a nonzero tangential limit.
            east = np.sum(dp[:, 1] * azimuth[:, 1]) * (1 if z > 0 else -1)
        else:
            east = np.sum(p * m * azimuth) * (r / h)
        xy = (radial * h + south * z) / r
        return (
            np.array([xy * cl - east * sl, xy * sl + east * cl, (radial * z - south * h) / r])
            * self.mu
            / r**2
        )


def egm96(data: bytes, degree: int) -> Harmonics:
    if degree not in (20, 40, 60, 90) or sha256(data).hexdigest() != EGM96_SHA256:
        raise ValueError("EGM96: 仅支持已核对的 ICGEM EGM96.gfc 版本及 20/40/60/90 阶")
    header, body = data.decode("ascii").split("end_of_head", 1)
    fields = {parts[0]: parts[1] for line in header.splitlines() if len(parts := line.split()) == 2}
    if (
        fields["modelname"] != "EGM96"
        or fields.get("norm", "fully_normalized") != "fully_normalized"
        or fields["tide_system"] != "tide_free"
        or int(fields["max_degree"]) < degree
    ):
        raise ValueError("EGM96: unsupported convention")
    c = np.zeros((degree + 1, degree + 1))
    s = np.zeros_like(c)
    seen = set()
    for line in StringIO(body):
        if not line.startswith("gfc "):
            continue
        _, i, j, a, b, *_ = line.split()
        l_degree, order = int(i), int(j)
        if l_degree > degree:
            break
        c[l_degree, order], s[l_degree, order] = float(a), float(b)
        seen.add((l_degree, order))
    if len(seen) != (degree + 1) * (degree + 2) // 2 - 2 or c[0, 0] != 1:
        raise ValueError("EGM96: incomplete coefficients")
    return Harmonics(c, s, float(fields["earth_gravity_constant"]), float(fields["radius"]))
