import pytest

from thermodensity.core.grid import GlobalGrid
from thermodensity.visualization.density_map import nearest_grid_point


@pytest.mark.parametrize(
    "latitude,longitude,expected",
    [
        (90, 180, (90, 0)),
        (-90, -180, (0, 0)),
        (-15.6, 62.2, (37, 121)),
        (0, 179.8, (45, 0)),
        (0, -178.9, (45, 1)),
        (91, 0, None),
        (0, 181, None),
    ],
)
def test_grid_pick_is_latitude_major_with_periodic_longitude(latitude, longitude, expected):
    assert nearest_grid_point(GlobalGrid(2), latitude, longitude) == expected
