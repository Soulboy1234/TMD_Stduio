"""Candidate A minus reference B at exact shared UTCs; no extrapolation."""

import numpy as np

from thermodensity.core.schemas import FloatArray


def rtn_difference(a: FloatArray, b: FloatArray, velocity_b: FloatArray) -> FloatArray:
    radial = b / np.linalg.norm(b, axis=1)[:, None]
    normal = np.cross(b, velocity_b)
    normal /= np.linalg.norm(normal, axis=1)[:, None]
    transverse = np.cross(normal, radial)
    delta = a - b
    return np.column_stack(
        (
            np.sum(delta * radial, axis=1),
            np.sum(delta * transverse, axis=1),
            np.sum(delta * normal, axis=1),
            np.linalg.norm(delta, axis=1),
        )
    )


def compare_trajectories(
    a: dict[str, FloatArray], b: dict[str, FloatArray]
) -> dict[str, FloatArray]:
    _, ia, ib = np.intersect1d(a["time_utc"], b["time_utc"], return_indices=True)
    if len(ia) == 0:
        raise ValueError("orbit comparison: no exact shared UTC samples; resampling not requested")
    position = rtn_difference(
        a["position_gcrs_m"][ia], b["position_gcrs_m"][ib], b["velocity_gcrs_m_s"][ib]
    )
    density_a, density_b = a["density_kg_m3"][ia], b["density_kg_m3"][ib]
    ratio = np.full(len(ia), np.nan)
    valid = np.isfinite(density_a) & np.isfinite(density_b) & (density_b > 0)
    np.divide(density_a, density_b, out=ratio, where=valid)
    return {
        "time_utc": a["time_utc"][ia],
        "rtn_and_distance_m": position,
        "density_difference_kg_m3": density_a - density_b,
        "density_ratio": ratio,
        "semimajor_difference_m": a["semimajor_axis_m"][ia] - b["semimajor_axis_m"][ib],
        "elapsed_s": a["elapsed_s"][ia],
    }


def longitude_difference(a: FloatArray, b: FloatArray) -> FloatArray:
    """Signed shortest A-minus-B angle; +180 degrees maps to -180 degrees."""
    return (a - b + 180) % 360 - 180
