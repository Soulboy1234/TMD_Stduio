"""Analytic time means and projection geometry; no atmospheric model or user data."""

from datetime import timedelta
from threading import Event

import numpy as np
import pytest

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.orbit.ground_track import ground_track
from thermodensity.services.desktop_workspace import DesktopWorkspace
from thermodensity.services.orbit_analysis import mean_losses, time_mean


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
        assert averages["schema_version"] == 3
        assert full[0]["mean_altitude_drop_m"] is None
        assert full[0]["previous_orbit"] is None
        assert full[0]["mean_semimajor_drop_m"] is None
        assert full[0]["mean_drag_semimajor_drop_m"] is None
        assert full[1]["mean_semimajor_drop_m"] == (
            full[0]["mean_semimajor_axis_m"] - full[1]["mean_semimajor_axis_m"]
        )
        assert full[1]["mean_drag_semimajor_drop_m"] == (
            full[0]["mean_drag_semimajor_change_m"] - full[1]["mean_drag_semimajor_change_m"]
        )
        assert full[1]["mean_drag_reference_height_drop_m"] == full[1]["mean_drag_semimajor_drop_m"]
        assert full[1]["mean_drag_semimajor_drop_m"] > 0
        assert full[1]["mean_drag_semimajor_drop_m"] == pytest.approx(
            full[1]["mean_semimajor_drop_m"], abs=1e-4
        )  # synthetic two-body + drag, no J2
        assert averages["units"]["mean_drag_semimajor_drop_m"] == "m/orbit"
        assert averages["daily"]["complete_count"] == 0
        page = workspace.orbit.results(run_id, offset=100, limit=1)["columns"]
        assert page["cumulative_altitude_drop_m"][0] == (
            thin["columns"]["altitude_m"][0] - page["altitude_m"][0]
        )
        assert page["cumulative_semimajor_drop_m"][0] == -page["total_semimajor_change_m"][0]
        assert page["cumulative_drag_semimajor_drop_m"][0] == -page["drag_semimajor_change_m"][0]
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
            import csv
            from io import StringIO

            assert json.loads(archive.read("orbit_averages.json")) == averages
            row = list(csv.DictReader(StringIO(archive.read("trajectory.csv").decode())))[100]
            assert float(row["cumulative_altitude_drop_m"]) == page["cumulative_altitude_drop_m"][0]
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
    result = mean_losses(rows)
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
    result = mean_losses(rows)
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
        # A valid cache digest from the previous analysis schema also needs rebuilding.
        from hashlib import sha256

        saved = json.loads(cache.read_text())
        saved["result"]["schema_version"] = 2
        saved["result_sha256"] = sha256(analysis._encoded(saved["result"])).hexdigest()
        cache.write_text(json.dumps(saved))
        assert reopened.averages(run_id, Event()) == expected
        assert calls == [True]
        calls.clear()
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


def test_utc_days_use_full_time_weighted_samples_and_independent_losses(tmp_path):
    """Synthetic nonuniform samples from noon to noon, including two complete UTC days."""
    from types import SimpleNamespace

    from thermodensity.services.orbit_analysis import _calculate_averages
    from thermodensity.services.orbit_store import OrbitWriter

    hours = [0, 8, 16, 30, 36, 40, 60, 72]
    writer = OrbitWriter(tmp_path / "trajectory.nc", "2025-01-01T12:00:00Z")
    try:
        writer.append(
            [
                dict(
                    elapsed_s=h * 3600,
                    altitude_m=400000 + h,
                    semimajor_axis_m=6700000 - 2 * h,
                    drag_semimajor_change_m=-3 * h,
                    longitude_deg=179 if h < 36 else -179,
                    latitude_deg=h,
                    density_kg_m3=None if h == 40 else 1e-12,
                    drag_acceleration_m_s2=h / 1e6,
                    cumulative_drag_delta_v_m_s=h * 2,
                    drag_work_j_kg=-h * 10,
                    relative_speed_m_s=7000 + h,
                    period_s=5400 - h,
                )
                for h in hours
            ]
        )
    finally:
        writer.close()
    data = _calculate_averages(
        SimpleNamespace(directory=lambda _: tmp_path),
        "synthetic",
        Event(),
        dict(epoch="2025-01-01T12:00:00Z", sha256={"trajectory.nc": "synthetic"}),
    )
    daily = data["daily"]
    assert daily["complete_count"] == 2
    first, a, b, last = daily["rows"]
    assert [r["complete"] for r in daily["rows"]] == [False, True, True, False]
    assert a["time_utc"] == "2025-01-02T12:00:00+00:00"
    assert a["mean_altitude_m"] == 400024
    assert a["mean_density_kg_m3"] == pytest.approx(1e-12, abs=1e-24)
    assert b["mean_density_kg_m3"] is None
    assert b["mean_density_std_kg_m3"] is None  # older file without this optional column
    assert abs(a["mean_longitude_deg"]) > 178
    assert a["mean_latitude_deg"] == 24
    assert a["mean_relative_speed_m_s"] == 7024
    assert a["mean_period_s"] == 5376
    assert a["mean_cumulative_drag_delta_v_m_s"] == 48
    assert a["mean_drag_work_j_kg"] == -240
    assert a["mean_drag_acceleration_m_s2"] == pytest.approx(24e-6)
    assert all(row["mean_semimajor_drop_m"] is None for row in (first, a, last))
    assert b["previous_day"] == 2
    assert b["mean_altitude_drop_m"] == -24
    assert b["mean_semimajor_drop_m"] == 48
    assert b["mean_drag_semimajor_drop_m"] == b["mean_drag_reference_height_drop_m"] == 72
    assert daily["units"]["mean_semimajor_drop_m"] == "m/day"
    assert daily["warnings"]


def test_losses_do_not_bridge_missing_values_or_mix_total_and_drag():
    rows = [
        dict(
            orbit=i + 1,
            complete=True,
            start_s=i,
            end_s=i + 1,
            mean_altitude_m=height,
            mean_semimajor_axis_m=axis,
            mean_drag_semimajor_change_m=drag,
        )
        for i, (height, axis, drag) in enumerate(
            [
                (500, 7000, 0),
                (None, 7002, -10),
                (450, 7001, None),
                (440, 6999, -17),
                (430, 6998, -22),
            ]
        )
    ]
    result = mean_losses(rows)
    assert [r["mean_semimajor_drop_m"] for r in result] == [None, -2, 1, 2, 1]
    assert [r["mean_drag_semimajor_drop_m"] for r in result] == [None, 10, None, None, 5]
    assert result[1]["previous_orbit"] is None  # legacy field refers to height only
    assert result[2]["mean_altitude_drop_m"] is None
    assert result[3]["mean_altitude_drop_m"] == 10


def test_singular_longitude_and_undefined_means_are_not_zero():
    from thermodensity.services.orbit_analysis import _longitude_mean

    assert _longitude_mean([0, 1], [0, 180], 0, 1) is None
    assert _longitude_mean([0, 1], [0, np.nan], 0, 1) is None
    assert abs(_longitude_mean([0, 1], [179, -179], 0, 1)) == pytest.approx(180)


def test_complete_days_no_drag_and_terminal_midnight():
    from thermodensity.orbit.time_system import OrbitClock, utc
    from thermodensity.services.orbit_analysis import _days, _statistics

    clock = OrbitClock(utc("2025-01-01T00:00:00Z"))
    times = np.array([0.0, 600.0, 86400.0, 172800.0])
    assert not list(_days(clock, times[:1]))
    arrays = dict(elapsed_s=times, drag_semimajor_change_m=np.zeros(4), altitude_m=400000 + times)
    daily = _statistics(arrays, clock, _days(clock, times), "day", Event())
    assert len(daily["rows"]) == daily["complete_count"] == 2
    assert daily["rows"][1]["mean_drag_semimajor_drop_m"] == 0
    assert daily["rows"][1]["mean_semimajor_drop_m"] is None
    assert daily["rows"][1]["mean_altitude_drop_m"] == -86400
    cancel = Event()
    cancel.set()
    with pytest.raises(SimulationCancelled):
        _statistics(arrays, clock, _days(clock, times), "day", cancel)
    with pytest.raises(ValueError, match="overlapping"):
        _statistics(arrays, clock, [daily["rows"][0]] * 2, "day", Event())


def test_non_midnight_epoch_has_exact_day_edges():
    from thermodensity.orbit.time_system import OrbitClock, utc
    from thermodensity.services.orbit_analysis import _days, _statistics

    clock = OrbitClock(utc("2025-01-01T08:00:00Z"))
    times = np.array([0, 57600, 144000, 144060], dtype=float)
    arrays = dict(elapsed_s=times, altitude_m=np.array([np.nan, 100.0, 200.0, np.nan]))
    data = _statistics(arrays, clock, _days(clock, times), "day", Event())
    first, full, last = data["rows"]
    assert first["end_s"] == full["start_s"] == 57600
    assert full["end_s"] == last["start_s"] == 144000
    assert full["mean_altitude_m"] == 150
    assert data["complete_count"] == 1
