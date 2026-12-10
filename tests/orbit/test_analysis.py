"""Analytic time means and projection geometry; no atmospheric model or user data."""

from datetime import timedelta
from threading import Event

import numpy as np
import pytest

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.orbit.ground_track import ground_track
from thermodensity.services.desktop_workspace import DesktopWorkspace
from thermodensity.services.orbit_analysis import altitude_drops, time_mean


def test_time_mean_is_duration_weighted_and_evaluates_partial_edges():
    times = np.array([0.0, 1.0, 10.0])
    values = np.array([0.0, 10.0, 0.0])
    assert time_mean(times, values, 0, 10) == pytest.approx(5)
    # Analytical piecewise linear integral from 0.5 to 5: 34.861111... / 4.5.
    expected = (3.75 + (10 + 50 / 9) * 4 / 2) / 4.5
    assert time_mean(times, values, 0.5, 5) == pytest.approx(expected)
    assert time_mean(times, [400000] * 3, 0, 10) == 400000
    assert time_mean(times, [4e-12] * 3, 0, 10) == pytest.approx(4e-12, abs=1e-25)
    assert time_mean(times, [0, np.nan, 0], 0, 10) is None
    with pytest.raises(ValueError, match="covered"):
        time_mean(times, values, -1, 10)
    with pytest.raises(ValueError, match="increasing"):
        time_mean([0, 0], [1, 2], 0, 1)
    with pytest.raises(ValueError, match="increasing"):
        time_mean([0, float("nan")], [1, 2], 0, 1)


def test_ground_track_polar_chord_less_than_180_is_broken():
    track = ground_track([0, 5, 170, 175], [70, 88, 87, 70])
    assert track["breaks"]["polar_projection"] == 1
    assert np.isnan(track["longitude_deg"][2])
    assert track["longitude_deg"].tolist()[:2] == [0, 5]
    assert track["longitude_deg"].tolist()[3:] == [170, 175]


def test_ground_track_dateline_missing_and_sparse_are_separate_segments():
    track = ground_track(
        [170, 179, -179, -170, np.nan, 10, 20],
        [1, 2, 3, 4, 5, 6, 7],
        [0, 1, 2, 3, 4, 5, 100],
        max_gap_s=10,
    )
    assert track["breaks"]["dateline"] == 1
    assert track["breaks"]["sparse"] == 1
    assert np.isnan(track["longitude_deg"]).sum() == 3
    assert np.isfinite(track["longitude_deg"][-1])
    assert not len(ground_track([], [])["longitude_deg"])


def test_ground_geometry_preserves_turn_instead_of_extrema_shortcut():
    times = np.linspace(0, np.pi, 101)
    lon, lat = 50 * times, 79 * np.sin(times)
    track = ground_track(lon, lat)
    kept = np.column_stack((track["longitude_deg"], track["latitude_deg"]))
    assert len(kept) < len(lon)
    assert np.max(kept[:, 1]) == 79
    # Independent distance of every source node to the closest retained chord.
    source = np.column_stack((lon, lat))
    errors = np.full(len(source), np.inf)
    for left, right in zip(kept[:-1], kept[1:], strict=True):
        direction = right - left
        f = np.clip((source - left) @ direction / np.dot(direction, direction), 0, 1)
        errors = np.minimum(
            errors, np.linalg.norm(source - (left + f[:, None] * direction), axis=1)
        )
    assert np.max(errors) <= 0.1 + 1e-10


def test_saved_run_averages_use_full_samples_keep_hashes_and_export(orbit_request, tmp_path):
    workspace = DesktopWorkspace.open(AppSettings(data_root=tmp_path / "isolated"))
    try:
        start = orbit_request.initial_state.epoch
        payload = orbit_request.model_dump(mode="json")
        payload.update(end=(start + timedelta(hours=5)).isoformat(), output_step_s=60)
        payload["initial_state"]["nu_deg"] = 45  # first and last intervals are partial
        payload["forces"]["drag"] = True
        result = workspace.orbit.run(payload, Event(), lambda _: None)
        run_id = result["run_id"]
        before = workspace.orbit.store.manifest(run_id)["sha256"]
        thin = workspace.orbit.results(run_id, budget=2)
        averages = workspace.orbit.averages(run_id, Event())
        assert averages["source_count"] > len(thin["columns"]["elapsed_s"])
        rows = averages["rows"]
        assert not rows[0]["complete"] and not rows[-1]["complete"]
        full = [r for r in rows if r["complete"]]
        assert len(full) == 2
        assert averages["schema_version"] == 2
        assert full[0]["mean_altitude_drop_m"] is None
        assert full[0]["previous_orbit"] is None
        assert (
            full[1]["mean_altitude_drop_m"]
            == full[0]["mean_altitude_m"] - full[1]["mean_altitude_m"]
        )
        assert full[1]["previous_orbit"] == full[0]["orbit"]
        assert "mean_altitude_change_m" not in full[1]
        assert all(row["mean_density_kg_m3"] == pytest.approx(4e-12, abs=1e-24) for row in rows)
        assert full[0]["mean_altitude_m"] > 400000  # WGS84 ellipsoid, not a-R
        token = Event()
        token.set()
        with pytest.raises(SimulationCancelled):
            workspace.orbit.averages(run_id, token)
        assert workspace.orbit.store.manifest(run_id)["sha256"] == before
        exported = workspace.orbit.export(run_id, Event())
        import json
        from zipfile import ZipFile

        with ZipFile(workspace.orbit.download(run_id, exported["export_id"])) as archive:
            assert json.loads(archive.read("orbit_averages.json")) == averages
    finally:
        workspace.close()


def test_no_drag_preserves_missing_mean_density(orbit_request, tmp_path):
    workspace = DesktopWorkspace.open(AppSettings(data_root=tmp_path / "isolated"))
    try:
        payload = orbit_request.model_copy(
            update={"end": orbit_request.initial_state.epoch + timedelta(minutes=10)}
        )
        result = workspace.orbit.run(payload.model_dump(mode="json"), Event(), lambda _: None)
        data = workspace.orbit.averages(result["run_id"], Event())
        assert data["complete_count"] == 0
        assert all(row["mean_density_kg_m3"] is None for row in data["rows"])
        assert all(row["mean_altitude_drop_m"] is None for row in data["rows"])
    finally:
        workspace.close()


def test_altitude_drops_are_individual_not_cumulative_and_keep_signed_rises():
    rows = [
        dict(
            orbit=i + 1, complete=True, start_s=i * 100, end_s=(i + 1) * 100, mean_altitude_m=height
        )
        for i, height in enumerate([400000, 399990, 399975, 399980, 399980])
    ]
    result = altitude_drops(rows)
    assert [r["mean_altitude_drop_m"] for r in result] == [None, 10, 15, -5, 0]
    assert [r["previous_orbit"] for r in result] == [None, 1, 2, 3, 4]
    assert "mean_altitude_drop_m" not in rows[0]


@pytest.mark.parametrize("gap", ["missing", "partial", "number", "time"])
def test_altitude_drops_do_not_bridge_missing_partial_or_skipped_revolutions(gap):
    rows = [
        dict(
            orbit=i + 1,
            complete=True,
            start_s=i * 100,
            end_s=(i + 1) * 100,
            mean_altitude_m=400000 - i * 10,
        )
        for i in range(4)
    ]
    if gap == "missing":
        rows[1]["mean_altitude_m"] = None
    elif gap == "partial":
        rows[1]["complete"] = False
    elif gap == "number":
        for row in rows[2:]:
            row["orbit"] += 1
    else:
        for row in rows[2:]:
            row["start_s"] += 10
            row["end_s"] += 10
    result = altitude_drops(rows)
    assert result[2]["mean_altitude_drop_m"] is None
    assert result[2]["previous_orbit"] is None
    assert result[3]["mean_altitude_drop_m"] == 10


def test_averages_cache_reopen_rebuild_and_force_keep_scientific_files(
    orbit_request, tmp_path, monkeypatch
):
    import json

    import thermodensity.services.orbit_analysis as analysis
    from thermodensity.services.orbit_service import OrbitService

    workspace = DesktopWorkspace.open(AppSettings(data_root=tmp_path / "isolated"))
    try:
        result = workspace.orbit.run(orbit_request.model_dump(mode="json"), Event(), lambda _: None)
        run_id = result["run_id"]
        directory = workspace.orbit.store.directory(run_id)
        original = {p.name: p.read_bytes() for p in directory.iterdir()}
        expected = workspace.orbit.averages(run_id, Event())
        cache = directory / "orbit_averages.cache.json"
        assert cache.is_file()
        calculate = analysis._calculate_averages
        calls = []

        def counted(*args):
            calls.append(True)
            return calculate(*args)

        monkeypatch.setattr(analysis, "_calculate_averages", counted)
        reopened = OrbitService(workspace.orbit.models, workspace.orbit.data_root)
        assert reopened.averages(run_id, Event()) == expected
        assert not calls
        # A valid JSON file with the wrong source binding is never reused.
        saved = json.loads(cache.read_text())
        saved["sources"]["trajectory.nc"] = "0" * 64
        cache.write_text(json.dumps(saved))
        assert reopened.averages(run_id, Event()) == expected
        assert len(calls) == 1
        # Truncated cache and modified result both rebuild from immutable originals.
        cache.write_text('{"result":')
        assert reopened.averages(run_id, Event()) == expected
        saved = json.loads(cache.read_text())
        saved["result"]["rows"][0]["mean_altitude_m"] = -1
        cache.write_text(json.dumps(saved))
        assert reopened.averages(run_id, Event()) == expected
        assert len(calls) == 3
        assert reopened.averages(run_id, Event(), recompute=True) == expected
        assert len(calls) == 4
        cache.unlink()  # legacy result, no derived file
        assert reopened.averages(run_id, Event()) == expected
        assert len(calls) == 5
        assert {name: (directory / name).read_bytes() for name in original} == original
        # A corrupt scientific input still fails integrity checks even with a cache.
        with (directory / "diagnostics.json").open("a") as stream:
            stream.write(" ")
        with pytest.raises(ValueError, match="SHA-256"):
            reopened.averages(run_id, Event())
    finally:
        workspace.close()
