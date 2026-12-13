"""Convert a user representation exactly once into a validated GCRS SI state."""

import numpy as np

from thermodensity.core.schemas import FloatArray
from thermodensity.orbit.elements import elements_to_state, state_to_elements
from thermodensity.orbit.frames import (
    EarthOrientation,
    geodetic,
    geographic_state,
    to_gcrs,
    to_itrs,
)
from thermodensity.orbit.schemas import InitialState
from thermodensity.orbit.time_system import utc


def initial_gcrs(initial: InitialState, eop: EarthOrientation) -> FloatArray:
    t = utc(initial.epoch)
    if initial.mode == "elements":
        assert initial.a_km is not None and initial.e is not None and initial.i_deg is not None
        assert (
            initial.raan_deg is not None
            and initial.argp_deg is not None
            and initial.nu_deg is not None
        )
        state = elements_to_state(
            initial.a_km * 1000,
            initial.e,
            initial.i_deg,
            initial.raan_deg,
            initial.argp_deg,
            initial.nu_deg,
        )
    elif initial.mode == "cartesian":
        assert initial.position_km is not None and initial.velocity_km_s is not None
        state = np.array((*initial.position_km, *initial.velocity_km_s)) * 1000.0
        if initial.frame == "ITRS":
            state = to_gcrs(state, t, eop)
    else:
        assert initial.longitude_deg is not None and initial.latitude_deg is not None
        assert initial.altitude_km is not None and initial.speed_km_s is not None
        assert initial.heading_deg is not None and initial.flight_path_deg is not None
        assert initial.velocity_kind is not None
        state = geographic_state(
            initial.longitude_deg,
            initial.latitude_deg,
            initial.altitude_km * 1000,
            initial.speed_km_s * 1000,
            initial.heading_deg,
            initial.flight_path_deg,
            initial.velocity_kind,
            t,
            eop,
        )
    state_to_elements(state)
    if geodetic(to_itrs(state, t, eop)[:3])[2] < 0:
        raise ValueError("initial_state: underground initial position")
    state.setflags(write=False)
    return state
