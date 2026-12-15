"""Evolution and reference assessment with synthetic, offline trajectories only."""

import base64
from copy import deepcopy
from hashlib import sha256
from threading import Event

import numpy as np
import pytest

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.services.desktop_workspace import DesktopWorkspace
from thermodensity.services.orbit_comparison import import_reference, statistics


def reference_payload(content, **kwargs):
    raw = content.encode() if isinstance(content, str) else content
    return (
        dict(
            content_base64=base64.b64encode(raw).decode(),
            source="synthetic offline fixture; not actual observations",
            kind="synthetic",
        )
        | kwargs
    )


@pytest.fixture
def comparison_runs(tmp_path, orbit_request):
    workspace = DesktopWorkspace.open(AppSettings(data_root=tmp_path / "isolated"))
    service = workspace.orbit
    payload = orbit_request.model_dump(mode="json")
    payload.update(end="2025-01-01T00:10:00Z", output_step_s=60)
    payload["forces"]["drag"] = True
    first = service.run(payload, Event(), lambda _: None)["run_id"]
    payload["environment"]["density_kg_m3"] *= 2
    second = service.run(payload, Event(), lambda _: None)["run_id"]
    yield service, first, second
    workspace.close()


def test_evolution_full_metrics_coordinates_controls_and_immutable_sources(comparison_runs):
    service, a, b = comparison_runs
    before = [service.store.manifest(run)["sha256"] for run in (a, b)]
    result = service.compare(dict(a=a, b=b), Event(), lambda _: None)
    assert result["mode"] == "evolution"
    assert [run["model_name"] for run in result["runs"]] == ["恒定密度", "恒定密度"]
    assert result["shared_samples"] == 11
    assert result["source_samples"] == [11, 11]
    assert result["density_only_controls"]
    assert result["different_controls"] == ["environment"]
    assert result["maximum_distance_m"] > 0
    assert result["metrics"]["difference_altitude_m"]["valid_samples"] == 11
    columns = result["columns"]
    raw_a, raw_b = (service.results(run)["columns"] for run in (a, b))
    keys = {q["key"] for q in result["quantities"]}
    assert len(keys) == 28
    assert {
        "drag_work_j_kg",
        "drag_force_n",
        "specific_energy_j_kg",
        "eccentricity",
        "raan_deg",
    } <= keys
    assert not any(key.startswith(("environment_", "driver_")) for key in keys)
    for key in keys:
        np.testing.assert_allclose(columns[f"a_{key}"], raw_a[key], equal_nan=True)
        np.testing.assert_allclose(columns[f"b_{key}"], raw_b[key], equal_nan=True)
        assert f"difference_{key}" in result["metrics"]
    np.testing.assert_allclose(columns["density_ratio"], 0.5)
    for label in ("a", "b"):
        assert result["ground_tracks"][label]["source_count"] == result["shared_samples"]
        assert result["spatial_tracks"][label]["source_count"] == result["shared_samples"]
        assert columns[f"{label}_position_itrs_m"].shape == (11, 3)
    assert result["metrics"]["difference_longitude_deg"]["maximum_absolute"] > 0
    assert result["metrics"]["difference_latitude_deg"]["maximum_absolute"] > 0
    np.testing.assert_allclose(
        columns["difference_altitude_m"], columns["a_altitude_m"] - columns["b_altitude_m"]
    )
    assert np.all(np.abs(columns["difference_longitude_deg"]) <= 180)
    assert result["runs"][0]["trajectory_sha256"] == before[0]["trajectory.nc"]
    assert [service.store.manifest(run)["sha256"] for run in (a, b)] == before


def test_reference_exact_utc_normalization_and_wgs84_distances(comparison_runs):
    service, a, b = comparison_runs
    original = service.results(a)["columns"]
    # Mix an equivalent timezone spelling with a Z UTC label; include an unmatched point.
    raw = (
        "\ufefftime_utc,longitude_deg,latitude_deg,altitude_m\r\n"
        + "\r\n".join(
            f"{stamp},{original['longitude_deg'][i]},{original['latitude_deg'][i]},"
            f"{original['altitude_m'][i]}"
            for i, stamp in ((0, "2024-12-31T19:00:00-05:00"), (10, "2025-01-01T00:10:00Z"))
        )
    ).encode()
    result = service.compare(
        dict(a=a, b=b, reference=reference_payload(raw)), Event(), lambda _: None
    )
    assert result["shared_samples"] == 2
    assert result["reference"]["kind"] == "synthetic"
    assert result["reference"]["sha256"] == sha256(raw).hexdigest()
    assert result["metrics"]["a_reference_distance_m"]["maximum_absolute"] == 0
    assert result["metrics"]["b_reference_distance_m"]["maximum_absolute"] > 0
    assert "columns" not in result["reference"]
    assert result["ground_tracks"]["reference"]["source_count"] == 2
    assert result["ground_tracks"]["reference"]["breaks"]["sparse"] == 1
    assert np.isnan(result["ground_tracks"]["reference"]["longitude_deg"][1])
    np.testing.assert_allclose(
        result["columns"]["reference_position_itrs_m"], result["columns"]["a_position_itrs_m"]
    )
    assert np.isnan(result["spatial_tracks"]["reference"]["position_itrs_m"][1]).all()
    raw_window = service.comparison_window(result["track_window_id"], 1)
    assert raw_window["total"] == 2
    assert raw_window["columns"]["time_utc"].tolist() == result["columns"]["time_utc"].tolist()
    assert np.diff(raw_window["columns"]["elapsed_s"])[0] == 600  # real reference gap retained
    with pytest.raises(ValueError, match="没有精确共同 UTC"):
        service.compare(
            dict(
                a=a,
                b=b,
                reference=reference_payload(
                    "time_utc,longitude_deg,latitude_deg,altitude_m\n2025-01-01T00:00:01Z,0,0,400000\n"
                ),
            ),
            Event(),
            lambda _: None,
        )


def test_longitude_wrap_and_control_mismatch(comparison_runs, monkeypatch):
    service, a, b = comparison_runs
    from thermodensity.services import orbit_comparison as module

    original = module.read_trajectory

    def modified(store, run, token):
        data = original(store, run, token)
        data["longitude_deg"][:] = 179 if run == a else -179
        data["raan_deg"][:] = 359 if run == a else 1
        data["argument_periapsis_deg"][:] = np.nan  # singular angle, never filled with zero
        return data

    monkeypatch.setattr(module, "read_trajectory", modified)
    config_a, config_b = service.request_snapshot(a), service.request_snapshot(b)
    config_a["spacecraft"]["mass_kg"]["value"] *= 2
    result = module.evolution_comparison(service.store, a, b, config_a, config_b, Event())
    assert result["confounding_controls"] == ["spacecraft"]
    assert not result["density_only_controls"]
    np.testing.assert_array_equal(result["columns"]["difference_longitude_deg"], -2)
    assert result["metrics"]["difference_longitude_deg"]["rmse"] == 2
    np.testing.assert_array_equal(result["columns"]["difference_raan_deg"], -2)
    assert result["metrics"]["difference_argument_periapsis_deg"]["valid_samples"] == 0
    assert result["metrics"]["difference_argument_periapsis_deg"]["final"] is None


def test_reference_distance_matches_independent_equatorial_geometry(comparison_runs, monkeypatch):
    service, a, _ = comparison_runs
    from thermodensity.services import orbit_comparison as module

    original = module.read_trajectory

    def equatorial_fixture(store, run, token):
        data = original(store, run, token)
        data["longitude_deg"][:] = data["latitude_deg"][:] = 0
        data["altitude_m"][:] = 400000
        return data

    monkeypatch.setattr(module, "read_trajectory", equatorial_fixture)
    header = "time_utc,longitude_deg,latitude_deg,altitude_m\n"
    for lon, altitude, expected in ((0, 401000, 1000), (180, 400000, 2 * (6378137 + 400000))):
        result = service.compare(
            dict(
                a=a,
                b=a,
                reference=reference_payload(header + f"2025-01-01T00:00:00Z,{lon},0,{altitude}\n"),
            ),
            Event(),
            lambda _: None,
        )
        assert result["metrics"]["a_reference_distance_m"]["rmse"] == pytest.approx(expected)


def test_metrics_precede_display_sampling_and_preserve_extrema(comparison_runs, monkeypatch):
    service, a, b = comparison_runs
    from thermodensity.services import orbit_comparison as module

    # Analytic synthetic orbit states: a single 100 m radial excursion among 10k samples.
    count, peak = 10000, 5432
    axis = np.arange(count, dtype=float)
    from datetime import UTC, datetime, timedelta

    base = {
        "time_utc": np.asarray(
            [
                (datetime(2025, 1, 1, tzinfo=UTC) + timedelta(seconds=int(t))).isoformat()
                for t in axis
            ]
        ),
        "elapsed_s": axis,
        "position_gcrs_m": np.tile([7e6, 0, 0], (count, 1)),
        "velocity_gcrs_m_s": np.tile([0, 7000.0, 0], (count, 1)),
        **{key: np.full(count, 400000.0 if key == "altitude_m" else 1.0) for key in module.FIELDS},
    }

    def synthetic(store, run, token):
        data = deepcopy(base)
        if run == a:
            data["position_gcrs_m"][peak, 0] += 100
            data["altitude_m"][peak] += 100
            data["density_kg_m3"][5050] = np.nan
            data["longitude_deg"][4001:6001] = 179
            data["longitude_deg"][6001:] = -179
        return data

    monkeypatch.setattr(module, "read_trajectory", synthetic)
    result = service.compare(dict(a=a, b=b), Event(), lambda _: None)
    assert len(result["columns"]["elapsed_s"]) < count
    assert peak in result["columns"]["elapsed_s"]
    assert result["metrics"]["distance_m"]["rmse"] == 1
    assert result["metrics"]["distance_m"]["bias"] == 0.01
    assert result["maximum_distance_m"] == 100
    assert np.count_nonzero(result["breaks"]["a_longitude_deg"]) >= 2
    assert np.count_nonzero(result["breaks"]["a_density_kg_m3"]) >= 2
    assert result["ground_tracks"]["a"]["source_count"] == count
    assert result["ground_tracks"]["a"]["breaks"]["dateline"] == 1
    assert np.isnan(result["ground_tracks"]["a"]["longitude_deg"]).any()
    # Regression: scalar extrema can be almost 200 s apart despite 1 s raw output.
    # Recent trajectories must use consecutive common originals, not these display nodes.
    display_times = result["columns"]["elapsed_s"]
    assert np.max(np.diff(display_times)) > result["track_max_gap_s"]["a"]
    page = service.track_points(run_id=None, window_id=result["track_window_id"], offset=0)
    assert page["total"] == count
    np.testing.assert_array_equal(page["columns"]["elapsed_s"], axis)
    np.testing.assert_array_equal(
        page["columns"]["a_longitude_deg"], synthetic(None, a, None)["longitude_deg"]
    )
    for index in (0, len(display_times) // 2, len(display_times) - 1):
        window = service.comparison_window(result["track_window_id"], index)
        raw_times = window["columns"]["elapsed_s"]
        assert len(raw_times) == 100
        np.testing.assert_array_equal(np.diff(raw_times), 1)
        assert raw_times[window["cursor_index"]] == display_times[index]
        np.testing.assert_array_equal(
            window["columns"]["a_longitude_deg"],
            synthetic(None, a, None)["longitude_deg"][window["start_index"] : window["stop_index"]],
        )


def test_window_expiry_invalid_cursor_and_raw_single_trajectory(comparison_runs):
    service, a, b = comparison_runs
    result = service.compare(dict(a=a, b=b), Event(), lambda _: None)
    token = result["track_window_id"]
    with pytest.raises(ValueError, match="范围"):
        service.comparison_window(token, -1)
    with pytest.raises(ValueError, match="范围"):
        service.comparison_window(token, len(result["columns"]["elapsed_s"]))
    service.compare(dict(a=a, b=b), Event(), lambda _: None)
    with pytest.raises(ValueError, match="失效"):
        service.comparison_window(token, 0)
    raw = service.results(a, recent_at_s=600, limit=100)
    assert raw["start_index"] == 0 and raw["stop_index"] == 11
    np.testing.assert_array_equal(raw["columns"]["elapsed_s"], np.arange(0, 601, 60))
    for value in (np.nan, np.inf, -1, 601):
        with pytest.raises(ValueError, match="window"):
            service.results(a, recent_at_s=value)


def test_old_optional_quantities_remain_missing_and_required_states_are_validated(tmp_path):
    from types import SimpleNamespace

    import h5netcdf
    import h5py

    from thermodensity.services.orbit_comparison import read_trajectory

    store = SimpleNamespace(directory=lambda _: tmp_path)
    with h5netcdf.File(tmp_path / "trajectory.nc", "w") as file:
        file.dimensions = {"sample": 2, "component": 3}
        file.attrs["valid_count"] = 2
        file.create_variable("time_utc", ("sample",), dtype=h5py.string_dtype())[...] = [
            "2025-01-01T00:00:00Z",
            "2025-01-01T00:01:00Z",
        ]
        file.create_variable("elapsed_s", ("sample",), dtype="f8")[...] = [0, 60]
        for name in ("position_gcrs_m", "velocity_gcrs_m_s"):
            file.create_variable(name, ("sample", "component"), dtype="f8")[...] = np.ones((2, 3))
    data = read_trajectory(store, "synthetic", Event())
    assert np.isnan(data["drag_work_j_kg"]).all()
    assert np.isnan(data["raan_deg"]).all()
    with h5netcdf.File(tmp_path / "trajectory.nc", "a") as file:
        # Rename a required state to emulate an incomplete legacy artifact.
        file._h5file.move("position_gcrs_m", "unavailable_position")
    with pytest.raises(ValueError, match="必要状态列"):
        read_trajectory(store, "synthetic", Event())


def test_revolution_comparison_keeps_own_utc_boundaries_and_only_full_common_circles(
    comparison_runs, monkeypatch
):
    service, a, b = comparison_runs
    from thermodensity.services import orbit_comparison as module

    original = module.read_trajectory

    def shifted(store, run, token):
        data = original(store, run, token)
        if run == b:
            data["elapsed_s"] += 120  # same common UTC, different run epoch
        return data

    def averages(store, run, token):
        offset = 120 if run == b else 0
        return dict(
            rows=[
                dict(
                    orbit=i,
                    complete=complete,
                    start_s=start + offset,
                    end_s=end + offset,
                    elapsed_s=(start + end) / 2 + offset,
                    start_utc=f"2025-01-01T00:0{start // 60}:00+00:00",
                    end_utc=f"2025-01-01T00:0{end // 60}:00+00:00",
                    mean_altitude_m=400000 - i,
                    mean_density_kg_m3=1e-12,
                    mean_altitude_drop_m=None if i == 1 else 1,
                )
                for i, (start, end, complete) in enumerate(
                    ((0, 60, False), (60, 180, True), (180, 240, True), (240, 300, False)), 1
                )
            ],
            method="synthetic full-circle means; not observations",
        )

    monkeypatch.setattr(module, "read_trajectory", shifted)
    monkeypatch.setattr(module, "orbit_averages", averages)
    result = service.compare(dict(a=a, b=b), Event(), lambda _: None)
    rows_a, rows_b = (result["averages"][label]["rows"] for label in ("a", "b"))
    assert [r["orbit"] for r in rows_a] == [2, 3]
    assert rows_a == rows_b  # B seconds converted to A's axis, original UTC preserved
    assert rows_a[0]["elapsed_s"] == 120
    assert rows_a[0]["start_utc"] == "2025-01-01T00:01:00+00:00"
    # Reference narrows the common interval: exclude full circles crossing its boundary.
    result = service.compare(
        dict(
            a=a,
            b=b,
            reference=reference_payload(
                "time_utc,longitude_deg,latitude_deg,altitude_m\n"
                "2025-01-01T00:02:00Z,0,0,400000\n2025-01-01T00:04:00Z,0,0,400000\n"
            ),
        ),
        Event(),
        lambda _: None,
    )
    assert [r["orbit"] for r in result["averages"]["a"]["rows"]] == [3]


def test_cancellation_missing_and_self_comparison(comparison_runs):
    service, a, _ = comparison_runs
    token = Event()
    token.set()
    with pytest.raises(SimulationCancelled):
        service.compare(dict(a=a, b=a), token, lambda _: None)
    result = service.compare(dict(a=a, b=a), Event(), lambda _: None)
    assert result["maximum_distance_m"] == 0
    assert not result["density_only_controls"]
    assert any("同一条记录" in warning for warning in result["warnings"])
    assert statistics([1, np.nan])["final"] is None
    assert statistics([np.nan])["rmse"] is None
    with pytest.raises(ValueError, match="mode"):
        service.compare(dict(a=a, b=a, mode="invalid"), Event(), lambda _: None)


@pytest.mark.parametrize(
    "row",
    [
        "2025-01-01T00:00:00,0,0,400000",  # missing timezone
        "2025-01-01T00:00:00Z,181,0,400000",
        "2025-01-01T00:00:00Z,0,-91,400000",
        "2025-01-01T00:00:00Z,0,0,nan",
        "2025-01-01T00:00:00Z,0,,400000",
        "2025-01-01T00:00:00Z,0,0,400000,extra",
        "2025-01-01T00:00:00Z,0,0,400000\n2025-01-01T00:00:00Z,0,0,400000",
        "2025-01-02T00:00:00Z,0,0,400000\n2025-01-01T00:00:00Z,0,0,400000",
    ],
)
def test_reference_rejects_invalid_coordinates_times_and_missing_samples(row):
    with pytest.raises(ValueError, match="row"):
        import_reference(
            reference_payload("time_utc,longitude_deg,latitude_deg,altitude_m\n" + row), Event()
        )


def test_reference_requires_source_purpose_units_bounded_utf8_and_data():
    header = "time_utc,longitude_deg,latitude_deg,altitude_m\n"
    for content, overrides in [
        (header, {}),
        (header, {"source": ""}),
        (header, {"kind": "unknown"}),
        (header.replace("altitude_m", "altitude_km"), {}),
        (b"\xff", {}),
        (b"a" * (2 * 1024 * 1024 + 1), {}),
    ]:
        with pytest.raises(ValueError):
            import_reference(reference_payload(content, **overrides), Event())
