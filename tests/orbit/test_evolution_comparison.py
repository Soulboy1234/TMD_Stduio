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
    assert result["shared_samples"] == 11
    assert result["source_samples"] == [11, 11]
    assert result["density_only_controls"]
    assert result["different_controls"] == ["environment"]
    assert result["maximum_distance_m"] > 0
    assert result["metrics"]["difference_altitude_m"]["valid_samples"] == 11
    columns = result["columns"]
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
        return data

    monkeypatch.setattr(module, "read_trajectory", modified)
    config_a, config_b = service.request_snapshot(a), service.request_snapshot(b)
    config_a["spacecraft"]["mass_kg"]["value"] *= 2
    result = module.evolution_comparison(service.store, a, b, config_a, config_b, Event())
    assert result["confounding_controls"] == ["spacecraft"]
    assert not result["density_only_controls"]
    np.testing.assert_array_equal(result["columns"]["difference_longitude_deg"], -2)
    assert result["metrics"]["difference_longitude_deg"]["rmse"] == 2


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
