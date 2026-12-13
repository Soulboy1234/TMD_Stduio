"""Independent display geometry checks using synthetic offline positions only."""

from threading import Event

import numpy as np
import pytest

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.orbit.spatial_track import spatial_track


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_itrs_track_uses_original_vertices_and_bounds_chord_error():
    # Dense enough that several original samples fit within the 10 m chord bound.
    angle = np.linspace(0, np.pi, 6001)
    original = np.column_stack((6778137 * np.cos(angle), 6778137 * np.sin(angle), angle * 100))
    result = spatial_track(original, np.arange(len(angle)), 10, Event())
    kept = result["position_itrs_m"]
    assert len(kept) < len(original)
    assert all(np.any(np.all(original == p, axis=1)) for p in kept)
    errors = np.full(len(original), np.inf)
    for a, b in zip(kept[:-1], kept[1:], strict=True):
        delta = b - a
        fraction = np.clip(np.sum((original - a) * delta, axis=1) / (delta @ delta), 0, 1)
        errors = np.minimum(
            errors, np.linalg.norm(original - (a + fraction[:, None] * delta), axis=1)
        )
    assert np.max(errors) <= result["tolerance_m"] + 1e-8
    assert result["frame"] == "ITRS / WGS84"


def test_sparse_missing_and_single_position_stay_visible_without_false_edges():
    original = [[6378137, 0, 0], [6379137, 0, 0], [np.nan] * 3, [6380137, 0, 0]]
    result = spatial_track(original, [0, 100, 101, 102], 10, Event())
    points = result["position_itrs_m"]
    assert np.isnan(points).all(axis=1).sum() == 2
    np.testing.assert_array_equal(points[[0, 2, 4]], np.array(original)[[0, 1, 3]])
    assert spatial_track([[6378137, 0, 0]], [0], 10, Event())["source_count"] == 1
    assert spatial_track(np.empty((0, 3)), [], 10, Event())["position_itrs_m"].shape == (0, 3)
    event = Event()
    event.set()
    with pytest.raises(SimulationCancelled):
        spatial_track(original, [0, 1, 2, 3], 10, event)
