"""Analytic RTN axes and byte-preserving parameter imports."""

from hashlib import sha256

import numpy as np
import pytest

from thermodensity.orbit.comparison import rtn_difference
from thermodensity.services.orbit_inputs import import_spacecraft_csv


def test_rtn_known_cartesian_axes():
    reference = np.array([[7e6, 0, 0], [0, 7e6, 0]])
    velocity = np.array([[0, 7000, 0], [-7000, 0, 0]])
    candidate = reference + np.array([1, 2, 3])
    np.testing.assert_allclose(
        rtn_difference(candidate, reference, velocity),
        [[1, 2, 3, np.sqrt(14)], [2, -1, 3, np.sqrt(14)]],
    )


def test_csv_keeps_original_bom_hash_and_reports_bad_rows():
    raw = b"\xef\xbb\xbftime_utc,area_m2\r\n2025-01-01T00:00:00Z,10\r\n2025-01-02T00:00:00Z,20\r\n"
    fields = import_spacecraft_csv(raw, "linear")
    assert fields["area_m2"]["file_sha256"] == sha256(raw).hexdigest()
    assert fields["area_m2"]["interpolation"] == "linear"
    with pytest.raises(ValueError, match="row 3"):
        import_spacecraft_csv(raw.replace(b",20", b",bad"), "step")
