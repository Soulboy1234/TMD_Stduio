"""Synthetic source rows and kernels verify the real driver path, entirely offline."""

import json
from dataclasses import replace
from datetime import timedelta
from threading import Event

import numpy as np
import pytest

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import DriverError, SimulationCancelled
from thermodensity.core.schemas import DensityField, DriverMode, SourceRecord
from thermodensity.models.drivers.database import IndexedValues
from thermodensity.models.drivers.jb2008 import Jb2008DatabaseProvider
from thermodensity.models.drivers.nrlmsis_database import NrlmsisDatabaseProvider
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.jb2008 import Jb2008
from thermodensity.models.nrlmsis21 import Nrlmsis21
from thermodensity.orbit.schemas import EnvironmentConfig, OrbitSimulationRequest
from thermodensity.orbit.time_system import utc
from thermodensity.services.desktop_workspace import DesktopWorkspace
from thermodensity.services.orbit_inputs import environment_template, import_environment_csv

START = utc("2025-01-01T21:30:00Z")
END = utc("2025-01-02T03:30:00Z")
MIDNIGHT = utc("2025-01-02T00:00:00Z")
DAY = timedelta(days=1)


class SyntheticReader:
    """No measured values: analytical rows make expected lag/history explicit."""

    def __init__(self):
        self.calls = []
        self.fail = False
        self.predicted = False
        self.future_flux = None
        self.quality = {}

    def read(self, product, parameter, times, unit, *, synchronize):
        assert not synchronize
        if self.fail:
            raise DriverError("synthetic missing source sample")
        tags = tuple(sorted(set(times)))
        self.calls.append((parameter, tags))
        values = {}
        for tag in tags:
            day = (tag - START.replace(hour=0, minute=0)).days
            if parameter == "ap":
                value = 4 if tag < utc("2025-01-02T00:00:00Z") else 200
            elif parameter == "Ap":
                value = 4 if day < 1 else 150
            elif parameter == "dTc":
                value = 100 + int((tag - START).total_seconds() / 3600) * 3
            elif parameter == "F10.7" and self.future_flux is not None:
                value = 120 if day <= 0 else self.future_flux
            else:
                value = 150 + day
            values[tag] = value
        source = SourceRecord(
            "synthetic-fixture",
            product.product_id,
            source_version="test-only-v1",
            file_hash="a" * 64,
            source_time_tags=tags,
            observation_revision_ids=tuple(range(len(tags))),
            quality_flags=("valid",),
            prediction_status="predicted" if self.predicted else "not_predicted",
        )
        if parameter not in self.quality:
            return IndexedValues(values, (source,))
        return IndexedValues(
            values,
            tuple(
                replace(
                    source,
                    quality_flags=(self.quality[parameter].get(tag, "definitive"),),
                    source_time_tags=(tag,),
                    observation_revision_ids=(i,),
                )
                for i, tag in enumerate(tags)
            ),
        )


@pytest.fixture
def setup_models(tmp_path, monkeypatch):
    workspace = DesktopWorkspace.open(AppSettings(data_root=tmp_path / "isolated"))
    reader = SyntheticReader()
    models = workspace.simulation.models
    models.resolver = DriverResolver(
        {
            (model, mode): provider
            for model, provider in (
                ("nrlmsis21", NrlmsisDatabaseProvider(reader)),
                ("jb2008", Jb2008DatabaseProvider(reader)),
            )
            for mode in (DriverMode.DATABASE, DriverMode.AUTOMATIC)
        }
    )

    def msis(dates, lons, lats, alts, **kwargs):
        result = np.ones((len(dates), 11))
        # Deliberately synthetic response to the actual seven model input columns.
        result[:, 0] = (1 + np.asarray(kwargs["aps"]).sum(axis=-1) / 100) * 1e-12
        return result

    def jb(self, request, drivers):
        return DensityField(
            request,
            self.get_metadata().model_version,
            np.asarray(1e-12 * (1 + drivers.values["dTc"] / 100)),
        )

    monkeypatch.setattr("thermodensity.models.nrlmsis21.pymsis.calculate", msis)
    monkeypatch.setattr(Jb2008, "calculate", jb)
    yield workspace, reader
    workspace.close()


def configuration(model="nrlmsis21", mode="database", activity="storm"):
    return EnvironmentConfig(
        kind="model",
        scenario="historical",
        source="synthetic test, not observations",
        model=model,
        driver_mode=mode,
        valid_start=START,
        valid_end=END,
        model_options=(("geomagnetic_activity", activity),) if model == "nrlmsis21" else (),
    )


def forecast_payload(orbit_request, mode="database", *, drag=True):
    start = orbit_request.initial_state.epoch
    end = start + timedelta(seconds=30)
    payload = orbit_request.model_dump(mode="json")
    payload.update(end=end.isoformat(), output_step_s=15)
    payload["forces"]["drag"] = drag
    payload["environment"] = configuration(mode=mode, activity="daily").model_dump(mode="json") | {
        "valid_start": start.isoformat(),
        "valid_end": end.isoformat(),
        "scenario": "forecast",
        "issued_at": (start - timedelta(hours=6)).isoformat(),
    }
    return payload


@pytest.mark.parametrize(("future", "expected"), [(120, 120), (201, 160)])
def test_forecast_excludes_post_issue_data_but_history_keeps_centered_flux(
    setup_models, orbit_request, future, expected
):
    """Only synthetic days +1..+40 vary. Historical F10.7a = (41*120 + 40*future)/81."""
    workspace, reader = setup_models
    reader.future_flux = future
    service = workspace.orbit
    payload = forecast_payload(orbit_request)
    historical = payload | {
        "environment": payload["environment"] | {"scenario": "historical", "issued_at": None}
    }
    run = service.run(historical, Event(), lambda _: None)
    assert run["manifest"]["status"] == "completed"
    assert run["manifest"]["scenario"] == "historical"
    traces = service.results(run["run_id"])["columns"]["drivers_json"]
    assert len(traces) == 3
    for row in traces:
        drivers = json.loads(row)
        assert drivers["F10.7"]["value"] == 120
        assert drivers["F10.7_81d"]["value"] == expected
    reader.calls.clear()
    with pytest.raises(ValueError, match="签发"):
        service.run(payload, Event(), lambda _: None)
    assert not reader.calls
    assert [r["run_id"] for r in service.history()["runs"]] == [run["run_id"]]
    assert list(service.store.root.iterdir()) == [service.store.directory(run["run_id"])]


@pytest.mark.parametrize("mode", ["database", "automatic"])
@pytest.mark.parametrize("drag", [True, False])
def test_forecast_preflight_rejects_period_before_provider_access(
    setup_models, orbit_request, mode, drag
):
    workspace, reader = setup_models
    payload = forecast_payload(orbit_request, mode, drag=drag)
    with pytest.raises(ValueError, match="签发"):
        workspace.orbit.preflight(payload)
    with pytest.raises(ValueError, match="签发"):
        workspace.orbit.run(payload, Event(), lambda _: None)
    assert not reader.calls
    assert not workspace.orbit.history()["runs"]
    assert not list(workspace.orbit.store.root.glob("*"))


@pytest.mark.parametrize("mode", ["database", "automatic"])
def test_forecast_evaluator_rejects_live_and_frozen_period(setup_models, mode):
    workspace, reader = setup_models
    models = workspace.simulation.models
    historical = configuration(mode=mode)
    frozen = models.prepare_orbit_evaluator(historical, (START, END)).config
    reader.calls.clear()
    for cfg in (historical, frozen):
        legacy = EnvironmentConfig.model_validate(
            cfg.model_dump() | {"scenario": "forecast", "issued_at": START}
        )
        with pytest.raises(ValueError, match="签发"):
            models.prepare_orbit_evaluator(legacy, (START, END))
    assert not reader.calls


def test_legacy_period_forecast_cannot_be_recomputed(setup_models, orbit_request, monkeypatch):
    workspace, reader = setup_models
    service = workspace.orbit
    payload = forecast_payload(orbit_request)
    historical = payload | {
        "environment": payload["environment"] | {"scenario": "historical", "issued_at": None}
    }
    run_id = service.run(historical, Event(), lambda _: None)["run_id"]
    # Simulate a legacy reader returning a period forecast with an intact frozen snapshot.
    # The HTTP integration test exercises the complete old file format and export.
    legacy = service.request_snapshot(run_id)
    legacy["environment"].update(scenario="forecast", issued_at=payload["environment"]["issued_at"])
    monkeypatch.setattr(service, "_read_request", lambda *_: legacy)
    reader.calls.clear()
    assert service.normalize(legacy)["environment"]["snapshot"]
    with pytest.raises(ValueError, match="签发"):
        service.compare_density(run_id, run_id, Event(), lambda _: None)
    with pytest.raises(ValueError, match="签发"):
        service.rerun_payload(run_id)
    with pytest.raises(ValueError, match="签发"):
        service.run(legacy, Event(), lambda _: None)
    assert not reader.calls
    assert [r["run_id"] for r in service.history()["runs"]] == [run_id]


@pytest.mark.parametrize("mode", ["database", "automatic"])
def test_period_storm_drivers_change_density_and_freeze_without_stage_reads(setup_models, mode):
    workspace, reader = setup_models
    models = workspace.simulation.models
    env = models.prepare_orbit_evaluator(configuration(mode=mode), (START, END))
    count = len(reader.calls)
    reader.fail = True
    before = env.sample(START, 0, 0, 400000)
    boundary = utc("2025-01-02T00:00:00Z")
    after = env.sample(boundary, 0, 0, 400000)
    traces = json.loads(after.drivers)
    assert after.density_kg_m3 > before.density_kg_m3 * 2
    assert traces["Ap"]["value"] == 150
    assert traces["ap_history"]["value"] == [200, 4, 4, 4, 4, 4]
    assert traces["F10.7"]["value"] == 150  # previous day, not request day's 151
    assert len(reader.calls) == count
    assert boundary in env.breakpoints(START, END)
    # JSON round-trip freezes provenance and all values, not just the first instant.
    frozen = EnvironmentConfig.model_validate_json(env.config.model_dump_json())
    assert frozen.snapshot[0].sources[0].file_hash == "a" * 64
    replay = models.prepare_orbit_evaluator(frozen, (START, END))
    assert replay.sample(boundary, 0, 0, 400000) == after
    assert len(reader.calls) == count
    with pytest.raises(ValueError, match="coverage"):
        replay.sample(END + timedelta(seconds=1), 0, 0, 400000)


def test_linear_storm_and_daily_are_distinct(setup_models):
    workspace, _ = setup_models
    models = workspace.simulation.models
    linear = models.prepare_orbit_evaluator(configuration(activity="storm_interp"), (START, END))
    _, prepared = linear._prepare(START + timedelta(hours=1), 0, 0, 400000)
    assert prepared.drivers.values["ap_history"][0] == 102  # midpoint 4 -> 200
    daily = models.prepare_orbit_evaluator(configuration(activity="daily"), (START, END))
    assert "ap_history" not in json.loads(daily.sample(START, 0, 0, 400000).drivers)


@pytest.mark.parametrize("second", ["provisional", "definitive"])
def test_midnight_ap_quality_persists_in_trajectory_and_frozen_replay(
    setup_models, orbit_request, second
):
    workspace, reader = setup_models
    service = workspace.orbit
    reader.quality["Ap"] = {MIDNIGHT: second}
    payload = orbit_request.model_dump(mode="json")
    payload["initial_state"]["epoch"] = (MIDNIGHT - timedelta(seconds=15)).isoformat()
    payload.update(end=(MIDNIGHT + timedelta(seconds=15)).isoformat(), output_step_s=15)
    payload["forces"]["drag"] = True
    payload["environment"] = configuration().model_dump(mode="json")
    preflight = service.preflight(payload)
    run = service.run(payload, Event(), lambda _: None)
    assert run["manifest"]["status"] == "completed"
    run_id = run["run_id"]
    rows = service.store.read(run_id)["columns"]["drivers_json"]
    ap = [json.loads(row)["Ap"] for row in rows]
    assert [p["value"] for p in ap] == [4, 150, 150]
    assert [p["quality"] for p in ap] == [["definitive"], [second], [second]]
    assert [p["source_indices"] for p in ap] == [[0], [1], [1]]
    assert all(p["quality_scope"] == "point" for p in ap)
    assert service.sample_at(run_id, 15)["columns"]["drivers_json"] == [rows[1]]
    snapshot = json.loads(
        (service.store.directory(run_id) / "environment_snapshot.json").read_text()
    )
    drivers = snapshot["environment_snapshot"]["snapshot"]
    sources = next(d["sources"] for d in drivers if d["name"] == "Ap")
    assert [s["quality_flags"] for s in sources] == [["definitive"], [second]]
    assert preflight["warnings"] == run["manifest"]["warnings"]
    assert preflight["warnings"].count("Ap 驱动：临时") == (second == "provisional")
    reader.fail = True
    replay = service.run(
        service.rerun_payload(run_id), Event(), lambda _: None, frozen_run_id=run_id
    )
    assert replay["manifest"]["warnings"] == preflight["warnings"]
    assert service.results(replay["run_id"])["columns"]["drivers_json"] == list(rows)


def test_single_provisional_day_warns_once(setup_models):
    workspace, reader = setup_models
    reader.quality["Ap"] = {MIDNIGHT: "provisional"}
    env = workspace.simulation.models.prepare_orbit_evaluator(
        configuration(activity="daily"), (MIDNIGHT, END)
    )
    assert env.provenance["warnings"].count("Ap 驱动：临时") == 1


def test_linear_nonzero_weights_including_equal_values_and_history_edges(setup_models):
    workspace, reader = setup_models
    reader.quality = {
        "Ap": {MIDNIGHT: "provisional", MIDNIGHT + DAY: "quicklook"},
        "F10.7": {MIDNIGHT: "quicklook", MIDNIGHT + 41 * DAY: "provisional"},
        "ap": {MIDNIGHT + timedelta(hours=3): "quicklook"},
    }
    env = workspace.simulation.models.prepare_orbit_evaluator(
        configuration(activity="storm_interp"), (START, END)
    )
    reader.fail = True
    before, edge, after = [
        json.loads(env.sample(MIDNIGHT + timedelta(microseconds=delta), 0, 0, 400000).drivers)
        for delta in (-1, 0, 1)
    ]
    assert before["Ap"]["quality"] == ["definitive", "provisional", "time_linear"]
    assert edge["Ap"]["quality"] == ["provisional", "time_linear"]
    assert after["Ap"]["value"] == edge["Ap"]["value"] == 150
    assert after["Ap"]["quality"] == ["provisional", "quicklook", "time_linear"]
    assert "quicklook" not in edge["F10.7"]["quality"]
    assert "quicklook" in after["F10.7"]["quality"]
    assert "provisional" not in edge["F10.7_81d"]["quality"]
    assert "provisional" in after["F10.7_81d"]["quality"]
    assert "quicklook" not in edge["ap_history"]["quality"]
    assert "quicklook" in after["ap_history"]["quality"]
    assert "Ap 驱动：临时、快报" in env.provenance["warnings"]


@pytest.mark.parametrize("activity", ["storm", "storm_interp"])
def test_ap_history_quality_follows_each_bin_and_both_means(setup_models, activity):
    workspace, reader = setup_models
    reader.quality["ap"] = {
        MIDNIGHT: "quicklook",
        MIDNIGHT - timedelta(hours=36): "provisional",
    }
    env = workspace.simulation.models.prepare_orbit_evaluator(
        configuration(activity=activity), (START, END)
    )
    edge, interior = [
        json.loads(env.sample(stamp, 0, 0, 400000).drivers)["ap_history"]
        for stamp in (MIDNIGHT, MIDNIGHT + timedelta(seconds=1))
    ]

    # Current bin then prior three bins, means of offsets 4–11 and 12–19.
    def mask(row):
        return [set(flags) & {"quicklook", "provisional"} for flags in row["component_quality"]]

    expected = [{"quicklook"}, set(), set(), set(), set(), {"provisional"}]
    assert mask(edge) == expected
    if activity == "storm_interp":
        expected[1] = {"quicklook"}  # right neighbour of the previous bin
    assert mask(interior) == expected


def test_automatic_file_aggregate_retains_window_scope(setup_models):
    workspace, _ = setup_models
    models = workspace.simulation.models
    env = models.prepare_orbit_evaluator(configuration(mode="automatic"), (START, END))
    config = env.config.model_dump()
    config["snapshot_provider"] = "pymsis-native"
    ap = next(d for d in config["snapshot"] if d["name"] == "Ap")
    ap["sources"][0].update(
        product_id="SW-All.csv",
        quality_flags=["unknown", "OBS", "INT"],
        observation_revision_ids=[],
    )
    replay = models.prepare_orbit_evaluator(EnvironmentConfig.model_validate(config), (START, END))
    point = json.loads(replay.sample(START, 0, 0, 400000).drivers)["Ap"]
    assert point["quality_scope"] == "window" and "source_indices" not in point
    assert point["quality"] == ["INT", "OBS", "unknown"]


def test_legacy_window_only_evidence_does_not_claim_point_quality(setup_models):
    workspace, _ = setup_models
    models = workspace.simulation.models
    env = models.prepare_orbit_evaluator(configuration(), (START, END))
    config = env.config.model_dump()
    ap = next(d for d in config["snapshot"] if d["name"] == "Ap")
    ap["sources"][0].update(
        quality_flags=["provisional"], source_time_tags=[], observation_revision_ids=[]
    )
    legacy = models.prepare_orbit_evaluator(EnvironmentConfig.model_validate(config), (START, END))
    point = json.loads(legacy.sample(START, 0, 0, 400000).drivers)["Ap"]
    assert point["quality_scope"] == "window" and "source_indices" not in point
    assert point["quality"] == ["provisional"]
    assert "Ap 驱动：临时" in legacy.provenance["warnings"]


def test_jb2008_dtc_hourly_rounding_and_solar_lags(setup_models):
    workspace, reader = setup_models
    reader.quality["dTc"] = {START.replace(minute=0): "quicklook"}
    env = workspace.simulation.models.prepare_orbit_evaluator(configuration("jb2008"), (START, END))
    reader.fail = True
    first = json.loads(env.sample(START, 0, 0, 400000).drivers)
    second = json.loads(env.sample(START + timedelta(hours=1), 0, 0, 400000).drivers)
    assert first["dTc"]["value"] == 100
    assert second["dTc"]["value"] == 102
    assert first["dTc"]["quality"] == ["definitive", "model_linear", "quicklook"]
    assert second["dTc"]["quality"] == ["definitive", "model_linear"]
    hour = json.loads(env.sample(START + timedelta(minutes=30), 0, 0, 400000).drivers)
    assert hour["dTc"]["source_indices"] == [1]
    assert "dTc 驱动：快报" in env.provenance["warnings"]
    assert first["F10.7"]["value"] == 149
    assert first["M10.7"]["value"] == 148
    assert first["Y10.7"]["value"] == 145
    assert (
        "model_linear"
        in env._prepare(START, 0, 0, 400000)[1]
        .drivers.provenance[-1]
        .sources[0]
        .interpolation_status
    )


@pytest.mark.parametrize("fault", ["gap", "fraction", "off_hour"])
def test_jb2008_rejects_invalid_frozen_dtc_nodes(setup_models, fault):
    workspace, reader = setup_models
    models = workspace.simulation.models
    env = models.prepare_orbit_evaluator(configuration("jb2008"), (START, END))
    reader.fail = True
    payload = env.config.model_dump(mode="json")
    driver = next(d for d in payload["snapshot"] if d["name"] == "dTc")
    samples = driver["components"][0]["samples"]
    if fault == "gap":
        del samples[1]
    elif fault == "fraction":
        samples[1][1] += 0.25
    else:
        for sample in samples:
            sample[0] = (utc(sample[0]) + timedelta(minutes=1)).isoformat()
    with pytest.raises(ValueError, match="dTc requires adjacent integer samples"):
        models.prepare_orbit_evaluator(EnvironmentConfig.model_validate(payload), (START, END))


def test_missing_predicted_and_cancelled_freeze_fail_closed(setup_models):
    workspace, reader = setup_models
    models = workspace.simulation.models
    reader.fail = True
    with pytest.raises(DriverError, match="missing"):
        models.prepare_orbit_evaluator(configuration(), (START, END))
    reader.fail = False
    reader.predicted = True
    with pytest.raises(DriverError, match="predicted"):
        models.prepare_orbit_evaluator(configuration(), (START, END))
    token = Event()
    token.set()
    with pytest.raises(SimulationCancelled):
        models.prepare_orbit_evaluator(configuration(), (START, END), token)


def test_run_persists_frozen_period_snapshot(setup_models, orbit_request):
    workspace, reader = setup_models
    env = configuration()
    request = OrbitSimulationRequest.model_validate(
        orbit_request.model_dump()
        | {
            "initial_state": orbit_request.initial_state.model_copy(update={"epoch": START}),
            "end": START + timedelta(minutes=2),
            "environment": env,
            "forces": {"drag": True, "j2": False, "corotation": True},
            "output_step_s": 30,
        }
    )
    result = workspace.orbit.run(request.model_dump(mode="json"), Event(), lambda _: None)
    assert result["manifest"]["status"] == "completed"
    saved = workspace.orbit.request_snapshot(result["run_id"])
    assert saved["environment"]["driver_mode"] == "database"
    assert saved["environment"]["snapshot"]
    reader.fail = True
    workspace.orbit.preflight(saved)  # a frozen request never re-reads providers


@pytest.mark.parametrize("model", [Nrlmsis21, Jb2008])
def test_environment_csv_roundtrip_units_width_hash_and_rejection(model):
    metadata = model().get_metadata()
    template = environment_template(metadata, START.isoformat(), END.isoformat())
    assert "time_utc" in template and "(sfu)" in template
    with pytest.raises(ValueError, match="number"):
        import_environment_csv(template.encode(), metadata, "step", "synthetic test")
    filled = template.replace("REPLACE_WITH_VALUE", "100")
    drivers = import_environment_csv(filled.encode(), metadata, "step", "synthetic test")
    assert all(len(part["file_sha256"]) == 64 for _, parts in drivers for part in parts)
    if model is Nrlmsis21:
        assert len(dict(drivers)["ap_history"]) == 6
    for broken in (
        filled.replace("(sfu)", "(wrong)", 1),
        filled.replace(END.isoformat(), START.isoformat()),
        filled.replace(",100", ",nan", 1),
        filled.replace(",100", ",999999", 1),
        filled.replace(",100", ",", 1),
    ):
        with pytest.raises(ValueError):
            import_environment_csv(broken.encode(), metadata, "step", "synthetic test")
    with pytest.raises(ValueError, match="UTF-8"):
        import_environment_csv(b"\xff", metadata, "step", "synthetic test")


def test_freeze_preserves_partial_provenance_and_rejects_incomplete_vectors(setup_models):
    from thermodensity.core.schemas import ProvenanceStatus

    workspace, reader = setup_models
    models = workspace.simulation.models
    provider = models.resolver._providers[("nrlmsis21", DriverMode.DATABASE)]
    original = provider.resolve

    class PartialProvider:
        def resolve(self, request, metadata):
            return replace(original(request, metadata), provenance_status=ProvenanceStatus.PARTIAL)

    models.resolver._providers[("nrlmsis21", DriverMode.DATABASE)] = PartialProvider()
    env = models.prepare_orbit_evaluator(configuration(), (START, END))
    assert env.config.snapshot_status == ProvenanceStatus.PARTIAL
    assert (
        env._prepare(START, 0, 0, 400000)[1].drivers.provenance_status == ProvenanceStatus.PARTIAL
    )
    template = environment_template(Nrlmsis21().get_metadata(), START.isoformat(), END.isoformat())
    text = template.replace("REPLACE_WITH_VALUE", "100")
    lines = [line.rsplit(",", 1)[0] for line in text.splitlines()]
    with pytest.raises(ValueError, match="every vector component"):
        import_environment_csv(
            "\n".join(lines).encode(), Nrlmsis21().get_metadata(), "step", "synthetic"
        )
    with pytest.raises(ValueError, match="2 MiB"):
        import_environment_csv(
            b"x" * (2 * 1024 * 1024 + 1), Nrlmsis21().get_metadata(), "step", "synthetic"
        )


def test_daily_template_matches_manual_model_option(setup_models):
    workspace, _ = setup_models
    result = workspace.orbit.environment_input(
        {
            "model": "nrlmsis21",
            "start": START.isoformat(),
            "end": END.isoformat(),
            "model_options": [["geomagnetic_activity", "daily"]],
        }
    )
    assert "Ap (index)" in result["content"] and "ap_history" not in result["content"]
    imported = workspace.orbit.environment_input(
        {
            "model": "nrlmsis21",
            "model_options": [["geomagnetic_activity", "daily"]],
            "source": "synthetic",
            "interpolation": "step",
        },
        result["content"].replace("REPLACE_WITH_VALUE", "100").encode(),
    )
    config = configuration().model_dump() | {
        "scenario": "hypothetical",
        "driver_mode": "manual",
        "drivers": imported["drivers"],
        "model_options": [["geomagnetic_activity", "daily"]],
    }
    env = workspace.simulation.models.prepare_orbit_evaluator(
        EnvironmentConfig.model_validate(config), (START, END)
    )
    assert "ap_history" not in json.loads(env.sample(START, 0, 0, 400000).drivers)


@pytest.mark.parametrize(
    "changes,message",
    [
        ({"orbit_driver_cadence_s": None}, "sampling is not declared"),
        ({"status": "unavailable"}, "unavailable"),
        (
            {"orbit_supported": False, "orbit_disabled_reason": "fixture limitation"},
            "fixture limitation",
        ),
        ({"model_options": {}}, "invalid"),
        ({"supported_driver_modes": frozenset({DriverMode.MANUAL})}, "unsupported"),
        ({"driver_interpolations": ("linear",)}, "interpolation"),
    ],
)
def test_invalid_orbit_capabilities_fail_before_freezing(
    setup_models, monkeypatch, changes, message
):
    workspace, reader = setup_models
    models = workspace.simulation.models
    adapter = models.registry.get("nrlmsis21")
    metadata = replace(adapter.get_metadata(), **changes)
    monkeypatch.setattr(adapter, "get_metadata", lambda: metadata)
    with pytest.raises(ValueError, match=message):
        models.prepare_orbit_evaluator(configuration(), (START, END))
    assert reader.calls == []


@pytest.mark.parametrize(
    "version,density,message",
    [
        ("wrong", 1e-12, "inconsistent"),
        (None, 0.0, "invalid model density"),
        (None, np.nan, "invalid model density"),
    ],
)
def test_orbit_rejects_inconsistent_or_nonphysical_adapter_output(
    setup_models, monkeypatch, version, density, message
):
    from types import SimpleNamespace

    workspace, _ = setup_models
    models = workspace.simulation.models
    environment = models.prepare_orbit_evaluator(configuration(), (START, END))
    adapter = models.registry.get("nrlmsis21")

    def invalid(request, drivers):
        return SimpleNamespace(
            request=request,
            model_version=version or adapter.get_metadata().model_version,
            density_kg_m3=density,
        )

    monkeypatch.setattr(adapter, "calculate", invalid)
    with pytest.raises(ValueError, match=message):
        environment.sample(START, 0, 0, 400_000)


def test_reference_path_freeze_and_replay(setup_models, orbit_request, monkeypatch):
    """Real registry and driver services with synthetic reader, states, and kernel."""
    workspace, reader = setup_models
    svc = workspace.orbit
    header = "time_utc,x_m,y_m,z_m,vx_m_s,vy_m_s,vz_m_s\n"
    rows = [
        f"{(START + timedelta(seconds=i)).isoformat()},6778137,{i * 7500},0,0,7500,0"
        for i in (0, 30)
    ]
    digest = svc.assets.put((header + "\n".join(rows)).encode())
    state = {
        "kind": "state",
        "frame": "GCRS",
        "files": [digest],
        "source": "synthetic",
        "satellite": "synthetic",
        "purpose": "synthetic",
    }
    env = configuration().model_dump(mode="json")
    env["sample_reference"] = state
    payload = orbit_request.model_dump(mode="json")
    payload.update(
        environment=env, output_step_s=10, end=(START + timedelta(seconds=30)).isoformat()
    )
    payload["initial_state"]["epoch"] = START.isoformat()
    payload["forces"]["drag"] = True
    first = svc.run(payload, Event(), lambda _: None)
    assert first["manifest"]["status"] == "completed"
    reader.fail = True
    src = first["run_id"]
    rerun = svc.run(svc.rerun_payload(src), Event(), lambda _: None, frozen_run_id=src)
    assert rerun["manifest"]["status"] == "completed"
    for run in [src, rerun["run_id"]]:
        assert svc.request_snapshot(run)["environment"]["sample_reference"] == state
        assert all(svc.results(run)["columns"]["density_kg_m3"] > 0)

    # Only the model inputs are frozen for A. Same-trajectory sampling must use B's geometry.
    coupled = svc.request_snapshot(src)
    coupled["environment"]["sample_reference"] = None
    b_id = svc.run(coupled, Event(), lambda _: None)["run_id"]
    with pytest.raises(ValueError, match="原路径"):
        svc.compare_density(b_id, src, Event(), lambda _: None)
    with monkeypatch.context() as patch:
        patch.setattr(svc.assets, "reference", lambda *_: pytest.fail("must not resample A's path"))
        result = svc.compare_density(src, b_id, Event(), lambda _: None)
    assert result["maximum_density_difference_kg_m3"] == 0
    assert "参考轨道" in result["warning"]
    payload["assessment"] = {
        "experiment": "density",
        "reference": {**state, "satellite": "another-satellite"},
        "role": "test",
        "group_id": "synthetic",
    }
    with pytest.raises(ValueError, match="卫星编号"):
        svc.preflight(payload)


@pytest.mark.parametrize(
    ("left", "right", "minute"),
    [(0, 45, 42), (0, 75, 22), (100, 10, 31), (50, 0, 33), (10, 15, 30), (45, 0, 42)],
)
def test_jb2008_density_and_frozen_orbit_half_kelvin(
    setup_models, monkeypatch, left, right, minute
):
    """Compare both driver paths to decimal half-up, without a native model."""
    from decimal import ROUND_HALF_UP, Decimal

    from thermodensity.core.schemas import SimulationRequest

    workspace, reader = setup_models
    models = workspace.simulation.models
    start = utc("2024-12-31T23:00:00Z")
    end = start + timedelta(hours=1)
    read = reader.read

    def source(product, parameter, times, unit, *, synchronize):
        data = read(product, parameter, times, unit, synchronize=synchronize)
        if parameter != "dTc":
            return data
        assert set(times) == {start, end}
        return IndexedValues({start: left, end: right}, data.sources)

    monkeypatch.setattr(reader, "read", source)
    middle = start + timedelta(minutes=minute)
    us = timedelta(microseconds=1)
    stamps = [start, middle - us, middle, middle + us, end]
    expected = []
    for stamp in stamps:
        delta = Decimal((stamp - start) // us) * (right - left) / Decimal(3_600_000_000)
        expected.append(int((left + delta).to_integral_value(rounding=ROUND_HALF_UP)))

    request = SimulationRequest(
        model="jb2008",
        time=stamps,
        altitude_km=400,
        latitude=0,
        longitude=0,
        driver_mode="database",
        synchronize=False,
    )
    direct = models.resolve_drivers(request, Jb2008().get_metadata(), None)
    config = configuration("jb2008").model_copy(update={"valid_start": start, "valid_end": end})
    env = models.prepare_orbit_evaluator(config, (start, end))
    reader.fail = True
    replay = models.prepare_orbit_evaluator(env.config, (start, end))
    for path in (env, replay):
        values = [json.loads(path.sample(t, 0, 0, 400000).drivers)["dTc"]["value"] for t in stamps]
        assert values == expected
    assert direct.values["dTc"].tolist() == expected


@pytest.mark.parametrize(
    "flag,option",
    [
        ("provisional", "allow_provisional"),
        ("unknown", "allow_unknown"),
        ("interpolated", "allow_interpolated"),
        ("predicted", "allow_predicted"),
    ],
)
def test_orbit_policy_revalidates_frozen_sources(setup_models, flag, option):
    from thermodensity.orbit.schemas import DriverQuality

    workspace, reader = setup_models
    models = workspace.simulation.models
    reader.quality["Ap"] = {MIDNIGHT: flag}
    if flag == "predicted":
        reader.predicted = True
        reader.quality.clear()
    cfg = configuration().model_copy(update={"quality": DriverQuality()})
    prepared = models.prepare_orbit_evaluator(cfg, (START, END))
    strict = DriverQuality(**{option: False})
    with pytest.raises(DriverError, match="quality policy"):
        models.prepare_orbit_evaluator(cfg.model_copy(update={"quality": strict}), (START, END))
    reader.calls.clear()
    with pytest.raises(DriverError, match="quality policy"):
        models.prepare_orbit_evaluator(
            prepared.config.model_copy(update={"quality": strict}), (START, END)
        )
    assert not reader.calls


def test_orbit_database_sync_only_during_freeze(setup_models, monkeypatch):
    workspace, reader = setup_models
    models = workspace.simulation.models
    seen = []
    original = reader.read

    def read(*args, synchronize):
        seen.append(synchronize)
        return original(*args, synchronize=False)

    monkeypatch.setattr(reader, "read", read)
    for enabled, requested in [(True, False), (False, True), (True, True)]:
        models.orbit_sync_allowed = lambda _model, enabled=enabled: enabled
        cfg = configuration().model_copy(update={"synchronize": requested})
        seen.clear()
        prepared = models.prepare_orbit_evaluator(cfg, (START, END))
        assert seen and set(seen) == {enabled and requested}
        seen.clear()
        prepared.sample(START, 0, 0, 400000)
        models.prepare_orbit_evaluator(prepared.config, (START, END))
        assert seen == []
    for cfg in [configuration(model="jb2008"), configuration(mode="automatic")]:
        seen.clear()
        models.prepare_orbit_evaluator(cfg.model_copy(update={"synchronize": True}), (START, END))
        assert not any(seen)
