"""Independent analytic central/J2 and tesseral checks, synthetic coefficients only."""

from threading import Event

import numpy as np
import pytest

from thermodensity.orbit.atmosphere import ConstantEnvironment
from thermodensity.orbit.constants import EARTH_RADIUS_M, J2, MU
from thermodensity.orbit.forces import gravity, j2
from thermodensity.orbit.gravity_field import Harmonics
from thermodensity.orbit.propagation import OrbitPropagator
from thermodensity.orbit.schemas import Forces


def synthetic():
    c = np.zeros((3, 3))
    c[0, 0] = 1
    c[2, 0] = -J2 / np.sqrt(5)
    return c, np.zeros_like(c)


@pytest.mark.parametrize(
    "xyz",
    [
        [0, 0, 6800000],
        [0, 0, -6800000],
        [6100000, -3000000, 1],
        [1200000, 1300000, 6500000],
        [0.00001, 0, 6800000],
    ],
)
def test_spherical_gradient(xyz):
    c, s = synthetic()
    # Non-zonal terms with a horizontal gradient at the poles.
    c[2, 1] = 2e-6
    s[2, 2] = -3e-6
    field = Harmonics(c, s, MU, EARTH_RADIUS_M)
    r = np.array(xyz, dtype=float)
    x, y, z = r
    d = np.linalg.norm(r)
    u, v = c[2, 1], s[2, 2]
    a = MU * EARTH_RADIUS_M**2 * np.sqrt(15) / d**5
    delta = a * (np.array([u * z + v * y, v * x, u * x]) - 5 * (u * x * z + v * x * y) * r / d**2)
    np.testing.assert_allclose(
        field.acceleration(r), gravity(r) + j2(r) + delta, rtol=0, atol=5e-13
    )


def test_harmonics_not_added_twice(orbit_request):
    from datetime import timedelta

    args = (ConstantEnvironment(0, "synthetic"), Event(), lambda _: None)
    a, b = [], []
    req = orbit_request.model_copy(
        update={
            "forces": Forces(drag=False),
            "end": orbit_request.initial_state.epoch + timedelta(minutes=10),
        }
    )
    OrbitPropagator().propagate(req, *args, a.extend)
    f = Forces(j2=False, egm96={"degree": 60, "sha256": "0" * 64})
    req = req.model_copy(update={"forces": f})
    with pytest.raises(ValueError):
        OrbitPropagator().propagate(req, *args, b.extend)
    OrbitPropagator(Harmonics(*synthetic(), MU, EARTH_RADIUS_M)).propagate(req, *args, b.extend)
    np.testing.assert_allclose(
        a[-1]["position_gcrs_m"], b[-1]["position_gcrs_m"], rtol=0, atol=1e-6
    )
    assert not np.any(b[-1]["j2_m_s2"])
    with pytest.raises(ValueError):
        Forces(egm96=f.egm96)


def test_coefficient_parser_with_synthetic_pin(monkeypatch):
    from hashlib import sha256

    from thermodensity.orbit import gravity_field as gf

    head = (
        "modelname EGM96\ntide_system tide_free\nmax_degree 21\n"
        f"radius {EARTH_RADIUS_M}\nearth_gravity_constant {MU}\nend_of_head\n"
    )
    terms = ["gfc 0 0 1 0"]
    for i in range(2, 22):
        for j in range(i + 1):
            terms.append(f"gfc {i} {j} {-J2 / np.sqrt(5) if (i, j) == (2, 0) else 0} 0")
    data = (head + "\n".join(terms)).encode()
    with pytest.raises(ValueError, match="EGM96"):
        gf.egm96(data, 20)

    def pinned(blob):
        monkeypatch.setattr(gf, "EGM96_SHA256", sha256(blob).hexdigest())
        return gf.egm96(blob, 20)

    field = pinned(data)
    r = np.array([6800000.0, 0.0, 0.0])
    np.testing.assert_allclose(field.acceleration(r), gravity(r) + j2(r), rtol=0, atol=5e-13)
    for bad in (
        data.replace(b"tide_free", b"zero_tide"),
        head.encode(),
        data.replace(b"0 0 1 0", b"0 0 0 0"),
    ):
        with pytest.raises(ValueError):
            pinned(bad)
