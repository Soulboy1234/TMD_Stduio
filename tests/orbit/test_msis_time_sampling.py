"""MSIS time approximation uses a synthetic kernel, never native model output."""

import csv
import json
from datetime import timedelta
from io import StringIO
from pathlib import Path
from threading import Event
from zipfile import ZipFile

import numpy as np
import pytest

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import ModelError
from thermodensity.orbit.schemas import EnvironmentConfig, OrbitSimulationRequest
from thermodensity.orbit.time_system import utc
from thermodensity.services.desktop_workspace import DesktopWorkspace


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    calls = []

    def kernel(dates, lons, lats, alts, **kwargs):
        assert np.all(dates == dates.astype("datetime64[s]"))
        calls.append((dates.copy(), lons.copy(), lats.copy(), alts.copy(), kwargs))
        result = np.ones((len(dates), 11))
        result[:, 0] = (4 + np.asarray(alts) / 1000) * 1e-12
        result[:, -1] = 1000
        return result

    monkeypatch.setattr("thermodensity.models.nrlmsis21.pymsis.calculate", kernel)
    with_workspace = DesktopWorkspace.open(AppSettings(data_root=tmp_path / "isolated"))

    # Any stage reaching a data provider or recording a point run is a regression.
    def forbidden(*args, **kwargs):
        raise AssertionError("stage must not access providers or point history")

    monkeypatch.setattr(with_workspace.simulation.models.resolver, "_providers", {})
    monkeypatch.setattr(with_workspace.simulation.models.history, "record", forbidden)
    yield with_workspace, calls
    with_workspace.close()


def config(start, end, *, storm=False):
    values = {"F10.7": (100, "sfu"), "F10.7_81d": (110, "sfu"), "Ap": (4, "index")}
    drivers = [
        (name, [{"value": value, "unit": unit, "source": "synthetic"}])
        for name, (value, unit) in values.items()
    ]
    if storm:
        drivers.append(
            (
                "ap_history",
                [
                    {"value": value, "unit": "index", "source": "synthetic"}
                    for value in (1, 2, 3, 4, 5, 6)
                ],
            )
        )
    return EnvironmentConfig.model_validate(
        {
            "kind": "model",
            "scenario": "hypothetical",
            "source": "synthetic mock",
            "model": "nrlmsis21",
            "valid_start": start,
            "valid_end": end,
            "drivers": drivers,
            "model_options": [("geomagnetic_activity", "storm" if storm else "daily")],
        }
    )


@pytest.mark.parametrize("scenario", ["hypothetical", "historical", "forecast"])
def test_research_scenarios_use_explicit_manual_inputs(workspace, orbit_request, scenario):
    workspace, calls = workspace
    start, end = utc("2025-01-01T00:00:00Z"), utc("2025-01-02T00:00:00Z")
    payload = config(start, end).model_dump(mode="json")
    payload.update(scenario=scenario, source="offline scenario fixture; not real observations")
    if scenario == "forecast":
        payload["issued_at"] = (start - timedelta(hours=6)).isoformat()
    env = workspace.simulation.models.prepare_orbit_evaluator(
        EnvironmentConfig.model_validate(payload), (start, end)
    )
    result = env.sample(start, 0, 0, 400000)
    trace = json.loads(result.drivers)
    assert trace["F10.7"]["value"] == 100
    assert ("predicted" in trace["F10.7"]["quality"]) == (scenario == "forecast")
    assert len(calls) == 1
    request = orbit_request.model_dump(mode="json")
    request.update(environment=payload, end=(start + timedelta(seconds=120)).isoformat())
    request["forces"]["drag"] = True
    run = workspace.orbit.run(request, Event(), lambda _: None)
    assert run["manifest"]["status"] == "completed"
    saved = workspace.orbit.request_snapshot(run["run_id"])
    assert saved["environment"]["scenario"] == scenario
    points = workspace.orbit.results(run["run_id"])["columns"]
    assert ("predicted" in json.loads(points["drivers_json"][-1])["F10.7"]["quality"]) == (
        scenario == "forecast"
    )


def test_manual_forecast_preserves_supplied_series_and_user_declaration(workspace, orbit_request):
    workspace, _ = workspace
    start = orbit_request.initial_state.epoch
    end = start + timedelta(seconds=30)
    cfg = config(start, end).model_dump(mode="json")
    cfg.update(scenario="forecast", issued_at=start.isoformat())
    flux = dict(cfg["drivers"])["F10.7"][0]
    flux.update(
        mode="series",
        value=None,
        interpolation="linear",
        samples=[[start.isoformat(), 100], [end.isoformat(), 120]],
    )
    payload = orbit_request.model_dump(mode="json")
    payload.update(environment=cfg, end=end.isoformat(), output_step_s=15)
    payload["forces"]["drag"] = True
    service = workspace.orbit
    preflight = service.preflight(payload)
    run = service.run(payload, Event(), lambda _: None)
    assert run["manifest"]["status"] == "completed"
    saved = service.request_snapshot(run["run_id"])["environment"]
    assert saved["source"] == cfg["source"]
    assert utc(saved["issued_at"]) == start
    rows = service.results(run["run_id"])["columns"]["drivers_json"]
    traces = [json.loads(row)["F10.7"] for row in rows]
    assert [trace["value"] for trace in traces] == [100, 110, 120]
    assert all("predicted" in trace["quality"] for trace in traces)
    for result in (preflight, run["manifest"]):
        assert any("用户声明" in warning for warning in result["warnings"])


@pytest.mark.parametrize(
    "error", ["empty", "source", "default", "driver_source", "unit", "validity", "series"]
)
def test_manual_forecast_declaration_checked_without_drag(workspace, orbit_request, error):
    workspace, calls = workspace
    start = orbit_request.initial_state.epoch
    end = start + timedelta(seconds=30)
    cfg = config(start, end).model_dump(mode="json")
    cfg.update(scenario="forecast", issued_at=start.isoformat())
    part = cfg["drivers"][0][1][0]
    if error == "empty":
        cfg["drivers"] = []
    elif error == "source":
        cfg["source"] = "  "
    elif error == "default":
        part["source"] = " 合成假设，可编辑 "
    elif error == "driver_source":
        part["source"] = " "
    elif error == "unit":
        part["unit"] = " "
    elif error == "validity":
        cfg["valid_end"] = (end - timedelta(seconds=1)).isoformat()
    else:
        part.update(
            mode="series",
            value=None,
            samples=[[start.isoformat(), 100], [(end - timedelta(seconds=1)).isoformat(), 120]],
        )
    payload = orbit_request.model_dump(mode="json")
    payload.update(environment=cfg, end=end.isoformat())
    assert not payload["forces"]["drag"]
    with pytest.raises(ValueError, match="forecast"):
        workspace.orbit.preflight(payload)
    with pytest.raises(ValueError, match="forecast"):
        workspace.simulation.models.prepare_orbit_evaluator(
            EnvironmentConfig.model_validate(cfg), (start, end)
        )
    assert not calls


def test_scenarios_reject_default_synthetic_inputs_and_invalid_forecast():
    start, end = utc("2025-01-01T00:00:00Z"), utc("2025-01-02T00:00:00Z")
    payload = config(start, end).model_dump(mode="json")
    payload["scenario"] = "forecast"
    with pytest.raises(ValueError, match="issued_at"):
        EnvironmentConfig.model_validate(payload)
    payload["issued_at"] = (start + timedelta(hours=1)).isoformat()
    with pytest.raises(ValueError, match="exceeds"):
        EnvironmentConfig.model_validate(payload)
    for scenario in ("historical", "forecast"):
        payload.update(scenario=scenario, issued_at=start.isoformat())
        payload["drivers"][0][1][0]["source"] = "合成假设，可编辑"
        with pytest.raises(ValueError, match="合成默认驱动"):
            EnvironmentConfig.model_validate(payload)
    request = json.loads(
        (Path(__file__).parents[1] / "fixtures/orbit/synthetic_request.json").read_text()
    )
    request["environment"].update(payload)
    request["environment"]["drivers"][0][1][0]["source"] = "offline fixture"
    request["environment"]["valid_end"] = "2025-01-01T12:00:00Z"
    request["forces"]["drag"] = True
    with pytest.raises(ValueError, match="not covered"):
        OrbitSimulationRequest.model_validate(request)


@pytest.mark.parametrize("storm", [False, True])
@pytest.mark.parametrize(
    "stamp",
    [
        "2024-12-31T23:59:59.999999Z",
        "2025-01-01T00:00:00Z",
        "2025-01-01T02:59:59.999999Z",
        "2025-01-01T03:00:00.123456Z",
    ],
)
def test_stage_keeps_position_and_actual_driver_time(workspace, storm, stamp):
    workspace, calls = workspace
    epoch = utc(stamp)
    start, end = epoch - timedelta(seconds=1), epoch + timedelta(seconds=1)
    environment = workspace.simulation.models.prepare_orbit_evaluator(
        config(start, end, storm=storm), (start, end)
    )
    first = environment.sample(epoch, 53.5, 122.3, 400123)
    second = environment.sample(epoch, -20, -80, 450456)
    assert first.density_kg_m3 != second.density_kg_m3  # no time-bucket density cache
    dates, lons, lats, alts, inputs = calls[-2]
    assert str(dates[0]) == epoch.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%S")
    np.testing.assert_array_equal([lons[0], lats[0], alts[0]], [122.3, 53.5, 400.123])
    assert inputs["geomagnetic_activity"] == (-1 if storm else 1)
    np.testing.assert_array_equal(inputs["aps"][0], [4, 1, 2, 3, 4, 5, 6] if storm else [4] * 7)
    audit = json.loads(first.drivers)
    assert audit["_model_evaluation"]["time_sampling"] == "previous_second"
    assert audit["_model_evaluation"]["effective_time_utc"] == [
        epoch.replace(microsecond=0).isoformat()
    ]
    assert [utc(tag) for tag in audit["Ap"]["time_tags"]] == [
        epoch.replace(hour=0, minute=0, second=0, microsecond=0)
    ]


def test_fractional_driver_boundary_and_coverage(workspace):
    workspace, calls = workspace
    start = utc("2024-12-31T23:59:59.750000Z")
    boundary = start + timedelta(seconds=0.5)
    end = start + timedelta(seconds=2)
    cfg = config(start, end)
    drivers = dict(cfg.drivers)
    drivers["Ap"] = (
        drivers["Ap"][0].model_copy(
            update={
                "mode": "series",
                "value": None,
                "interpolation": "step",
                "samples": ((start, 4), (boundary, 80), (end, 80)),
            }
        ),
    )
    cfg = cfg.model_copy(update={"drivers": tuple(drivers.items())})
    environment = workspace.simulation.models.prepare_orbit_evaluator(cfg, (start, end))
    for stamp, expected in [
        (start, 4),
        (boundary - timedelta(microseconds=1), 4),
        (boundary, 80),
        (end, 80),
    ]:
        environment.sample(stamp, 0, 0, 400000)
        assert calls[-1][-1]["aps"][0, 0] == expected
    assert boundary in environment.breakpoints(start, end)
    with pytest.raises(ValueError, match="coverage"):
        environment.sample(end + timedelta(microseconds=1), 0, 0, 400000)
    for mode in ("automatic", "database"):
        with pytest.raises(ValueError, match="cannot be mixed"):
            workspace.simulation.models.prepare_orbit_evaluator(
                cfg.model_copy(update={"driver_mode": mode}), (start, end)
            )


@pytest.mark.parametrize(
    "invalid,error_type,match",
    [
        ("missing", ValueError, "missing required"),
        ("range", ValueError, "outside model range"),
        ("width", ValueError, "component"),
        ("strict", ModelError, "whole-second"),
    ],
)
def test_approximation_keeps_input_validation(workspace, invalid, error_type, match):
    workspace, calls = workspace
    start = utc("2025-01-01T00:00:00.123456Z")
    end = start + timedelta(seconds=10)
    cfg = config(start, end)
    drivers = dict(cfg.drivers)
    if invalid == "missing":
        del drivers["Ap"]
    elif invalid == "range":
        drivers["Ap"] = (drivers["Ap"][0].model_copy(update={"value": 401}),)
    elif invalid == "width":
        drivers["Ap"] = ()
    else:
        cfg = cfg.model_copy(
            update={
                "model_options": (*cfg.model_options, ("time_sampling", "strict")),
            }
        )
    cfg = cfg.model_copy(update={"drivers": tuple(drivers.items())})
    with pytest.raises(error_type, match=match):
        workspace.simulation.models.prepare_orbit_evaluator(cfg, (start, end))
    assert not calls


def test_propagation_saves_time_policy_and_can_reopen(workspace, orbit_request):
    workspace, calls = workspace
    start = utc("2024-12-31T23:59:59.750000Z")
    end = start + timedelta(seconds=8.5)
    payload = orbit_request.model_dump(mode="json")
    payload["initial_state"]["epoch"] = start.isoformat()
    payload["end"] = end.isoformat()
    payload["environment"] = config(start, end).model_dump(mode="json")
    payload["forces"]["drag"] = True
    payload["output_step_s"] = 2
    service = workspace.orbit
    option = next(m for m in service.options()["models"] if m["id"] == "nrlmsis21")
    assert option["enabled"] and option["orbit_model_options"] == {
        "time_sampling": "previous_second"
    }
    preflight = service.preflight(payload)
    assert any("整秒" in warning for warning in preflight["warnings"])
    result = service.run(payload, Event(), lambda _: None)
    assert result["manifest"]["status"] == "completed"
    run_id = result["run_id"]
    snapshot = json.loads(
        (service.store.directory(run_id) / "environment_snapshot.json").read_text()
    )
    assert snapshot["effective_model_options"]["time_sampling"] == "previous_second"
    points = service.store.read(run_id)["columns"]
    assert points["time_utc"][0] == start.isoformat()
    assert points["time_utc"][-1] == end.isoformat()
    assert json.loads(points["drivers_json"][0])["_model_evaluation"]["effective_time_utc"] == [
        "2024-12-31T23:59:59+00:00"
    ]
    assert calls
    request = OrbitSimulationRequest.model_validate(service.rerun_payload(run_id))
    assert request.environment.model == "nrlmsis21"
    exported = service.export(run_id, Event())
    with ZipFile(service.download(run_id, exported["export_id"])) as archive:
        frozen = json.loads(archive.read("environment_snapshot.json"))
        assert frozen["effective_model_options"]["time_sampling"] == "previous_second"
        row = next(csv.DictReader(StringIO(archive.read("trajectory.csv").decode())))
        assert json.loads(row["drivers_json"])["_model_evaluation"]["effective_time_utc"] == [
            "2024-12-31T23:59:59+00:00"
        ]


def test_exact_driver_reuse_keeps_bins_geometry_and_metadata_frozen(workspace, monkeypatch):
    workspace, calls = workspace
    start, end = utc("2024-12-31T23:59:59.75Z"), utc("2025-01-01T03:00:02Z")
    models = workspace.simulation.models
    environment = models.prepare_orbit_evaluator(config(start, end, storm=True), (start, end))
    original = models.resolve_drivers
    resolved = []

    def resolve(*args, **kwargs):
        resolved.append(1)
        return original(*args, **kwargs)

    def metadata_forbidden(*args):
        raise AssertionError("package metadata must not be reread per stage")

    monkeypatch.setattr(models, "resolve_drivers", resolve)
    monkeypatch.setattr("thermodensity.models.nrlmsis21.version", metadata_forbidden)
    stamp = utc("2025-01-01T00:00:00.2Z")
    first = environment.sample(stamp, 20, 30, 400000)
    second = environment.sample(stamp + timedelta(seconds=10), -20, -30, 450000)
    assert len(resolved) == 1
    assert first.density_kg_m3 != second.density_kg_m3
    with pytest.raises(ModelError, match="0–1000"):
        environment.sample(stamp, 0, 0, 1001000)
    environment.sample(utc("2025-01-01T03:00:00Z"), 0, 0, 400000)
    assert len(resolved) == 2
    environment.sample(start, 0, 0, 400000)
    assert len(resolved) == 3  # UTC year/day changes also invalidate the driver tags.
    assert len(calls) == 4


def test_driver_reuse_does_not_round_linear_values(workspace, monkeypatch):
    workspace, _ = workspace
    start, end = utc("2025-01-01T00:00:00Z"), utc("2025-01-01T00:00:10Z")
    cfg = config(start, end)
    drivers = dict(cfg.drivers)
    drivers["F10.7"] = (
        drivers["F10.7"][0].model_copy(
            update={
                "mode": "series",
                "value": None,
                "interpolation": "linear",
                "samples": ((start, 100), (end, 100.000001)),
            }
        ),
    )
    cfg = cfg.model_copy(update={"drivers": tuple(drivers.items())})
    models = workspace.simulation.models
    environment = models.prepare_orbit_evaluator(cfg, (start, end))
    original = models.resolve_drivers
    resolved = []

    def resolve(*args, **kwargs):
        result = original(*args, **kwargs)
        resolved.append(float(result.values["F10.7"]))
        return result

    monkeypatch.setattr(models, "resolve_drivers", resolve)
    for seconds in (1, 1.000001, 1.000002):
        environment.sample(start + timedelta(seconds=seconds), 0, 0, 400000)
    assert len(resolved) == 3 and resolved[0] < resolved[1] < resolved[2]
