"""Analytic synthetic cases and published ERFA numeric references; no observations."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from thermodensity.orbit.constants import EARTH_RADIUS_M, MU
from thermodensity.orbit.elements import elements_to_state, state_to_elements
from thermodensity.orbit.frames import (
    EarthOrientation,
    geodetic,
    geographic_state,
    rotation,
    to_gcrs,
    to_itrs,
)
from thermodensity.orbit.time_system import OrbitClock, duration_end, utc

EPOCH = datetime(2025, 1, 1, tzinfo=UTC)
EOP = EarthOrientation("simplified_zero", "synthetic zero EOP test only")


def test_independent_astropy_full_state_reference():
    import json
    from pathlib import Path

    reference = json.loads(
        (Path(__file__).parents[1] / "fixtures/orbit/astropy_frames.json").read_text()
    )
    for point in reference["samples"]:
        eop = EarthOrientation(
            "iers",
            reference["source"],
            tuple((utc(t), d, x, y) for t, d, x, y in point["eop_samples"]),
        )
        actual = to_itrs(np.array(point["gcrs_si"]), utc(point["epoch"]), eop)
        np.testing.assert_allclose(actual[:3], point["itrs_si"][:3], rtol=0, atol=1e-5)
        np.testing.assert_allclose(actual[3:], point["itrs_si"][3:], rtol=0, atol=1e-4)


def test_public_erfa_rotation_reference():
    # ERFA 2.0.1 t_erfa_c.c t_c2t06a; TT=UT1=MJD 53736.
    # UTC is 65.184 s earlier than TT at this epoch; DUT1=65.184 is not a physical EOP.
    # Instead freeze the published TT/UT1 call by patching only the timescale boundary below.
    from unittest.mock import patch

    expected = np.array(
        [
            [-0.1810332128305897282, 0.9834769806938592296, 0.6555550962998436505e-4],
            [-0.9834768134136214897, -0.1810332203649130832, 0.5749800844905594110e-3],
            [0.5773474024748545878e-3, 0.3961816829632690581e-4, 0.9999998325501747785],
        ]
    )
    eop = EarthOrientation(
        "iers",
        "ERFA published numerical fixture",
        (
            (
                EPOCH - timedelta(days=1),
                0.0,
                np.rad2deg(2.55060238e-7) * 3600,
                np.rad2deg(1.860359247e-6) * 3600,
            ),
            (
                EPOCH + timedelta(days=1),
                0.0,
                np.rad2deg(2.55060238e-7) * 3600,
                np.rad2deg(1.860359247e-6) * 3600,
            ),
        ),
    )
    with (
        patch("thermodensity.orbit.frames.erfa.taitt", return_value=(2400000.5, 53736.0)),
        patch("thermodensity.orbit.frames.erfa.utcut1", return_value=(2400000.5, 53736.0)),
    ):
        np.testing.assert_allclose(rotation(EPOCH, eop), expected, rtol=0, atol=1e-12)


def test_public_wgs84_reference():
    # ERFA 2.0.1 t_gc2gd; independently published expected numbers.
    lon, lat, height = geodetic(np.array([2e6, 3e6, 5.244e6]))
    assert np.deg2rad(lon) == pytest.approx(0.9827937232473290680, abs=1e-14)
    assert np.deg2rad(lat) == pytest.approx(0.97160184819075459, abs=1e-14)
    assert height == pytest.approx(331.4172461426059892, abs=1e-8)


@pytest.mark.parametrize("i", [0, 45, 90, 135, 180])
@pytest.mark.parametrize("e", [0, 0.1])
def test_elements_singularities_and_motion_direction(i, e):
    state = elements_to_state(7e6, e, i, 23, 47, 101)
    actual = state_to_elements(state)
    assert actual.semimajor_axis_m == pytest.approx(7e6)
    assert actual.eccentricity == pytest.approx(e, abs=1e-14)
    assert actual.inclination_deg == pytest.approx(i)
    if e == 0:
        assert actual.argument_periapsis_deg is None and actual.true_anomaly_deg is None
    if i in (0, 180):
        assert actual.raan_deg is None


def test_analytic_axis_aligned_elliptic_state():
    # Periapsis on +x, velocity on -z for this polar orientation.
    a, e = 7e6, 0.05
    state = elements_to_state(a, e, 90, 0, 0, 270)
    np.testing.assert_allclose(state[:3], [0, 0, -a * (1 - e * e)], atol=1e-8)
    np.testing.assert_allclose(
        state[3:],
        [np.sqrt(MU / (a * (1 - e * e))), 0, e * np.sqrt(MU / (a * (1 - e * e)))],
        atol=1e-10,
    )


@pytest.mark.parametrize("inclination", [1e-7, 1e-6, 180 - 1e-7, 180 - 1e-6])
def test_near_equatorial_inclination_keeps_state_precision(inclination):
    state = elements_to_state(7e6, 0.01, inclination, 23, 47, 101)
    elements = state_to_elements(state)
    assert elements.inclination_deg == pytest.approx(inclination, abs=1e-12)
    recovered = elements_to_state(
        elements.semimajor_axis_m,
        elements.eccentricity,
        elements.inclination_deg,
        elements.raan_deg,
        elements.argument_periapsis_deg,
        elements.true_anomaly_deg,
    )
    np.testing.assert_allclose(recovered[:3], state[:3], rtol=0, atol=1e-7)
    np.testing.assert_allclose(recovered[3:], state[3:], rtol=0, atol=1e-10)


def test_enu_and_rotating_velocity():
    inertial = geographic_state(0, 0, 400e3, 7700, 90, 0, "inertial_enu", EPOCH, EOP)
    relative = geographic_state(0, 0, 400e3, 7700, 90, 0, "earth_relative", EPOCH, EOP)
    fixed = to_itrs(relative, EPOCH, EOP)
    np.testing.assert_allclose(fixed, [EARTH_RADIUS_M + 400e3, 0, 0, 0, 7700, 0], atol=2e-8)
    # Independent sidereal rotation estimate: ~494 m/s at 400 km, eastward.
    difference = to_itrs(relative, EPOCH, EOP)[3:] - to_itrs(inertial, EPOCH, EOP)[3:]
    assert difference[1] == pytest.approx(7.292115e-5 * (EARTH_RADIUS_M + 400e3), abs=0.01)
    np.testing.assert_allclose(to_gcrs(fixed, EPOCH, EOP), relative, atol=1e-8)


@pytest.mark.parametrize(
    "invalid",
    [
        "2025-01-01T12:00:00+00:60",
        "2025-01-01X12:00:00Z",
        "2025-01-01T12:00.5Z",
        "0001-01-01T00:00:00+01:00",
    ],
)
def test_orbit_rejects_malformed_or_overflowing_utc(invalid):
    with pytest.raises(ValueError, match="epoch"):
        utc(invalid)


def test_time_and_eop_fail_closed():
    assert utc("2025-01-01T01:30:00+01:30") == utc("2025-01-01T00:00:00Z")
    with pytest.raises(ValueError, match="timezone"):
        utc("2025-01-01")
    leap = OrbitClock(utc("2016-12-31T23:59:59Z"))
    assert leap.seconds(utc("2017-01-01T00:00:00Z")) == pytest.approx(2)
    with pytest.raises(ValueError, match="leap second"):
        leap.validate_window(utc("2017-01-01T00:00:00Z"))
    clock = OrbitClock(EPOCH)
    assert clock.at(86400.123456) == EPOCH + timedelta(seconds=86400.123456)
    assert duration_end(utc("2024-01-31T10:00:00Z"), 1.0, "months") == utc("2024-02-29T10:00:00Z")
    with pytest.raises(ValueError, match="EOP|eop"):
        EarthOrientation("iers", "missing")


@pytest.mark.parametrize("step", [1e-7, 2.6e-6])
def test_output_interval_requires_representable_utc_samples(orbit_request, step):
    from thermodensity.orbit.schemas import OrbitSimulationRequest

    payload = orbit_request.model_dump(mode="json")
    payload.update(end=EPOCH + timedelta(microseconds=3), output_step_s=step)
    with pytest.raises(ValueError, match="output_step_s"):
        OrbitSimulationRequest.model_validate(payload)


@pytest.mark.parametrize("state", [[0] * 6, [7e6, 0, 0, 100, 0, 0], [7e6, 0, 0, 0, 20000, 0]])
def test_reject_degenerate_and_unbound(state):
    with pytest.raises(ValueError):
        state_to_elements(np.array(state, dtype=float))
