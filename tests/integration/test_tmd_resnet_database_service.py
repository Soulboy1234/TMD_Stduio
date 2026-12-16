"""Actual isolated DuckDB + synthetic observations/backend; never fetch upstream."""

from datetime import UTC, datetime, timedelta
from threading import Event

import numpy as np
import pytest

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import DriverError, SimulationCancelled
from thermodensity.core.operation import operation_context
from thermodensity.data.ingestion.archive import store_raw
from thermodensity.data.providers.omni import OmniProvider
from thermodensity.data.providers.omni_daily import DAILY_PRODUCT
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.types import Observation, ProcessingLevel, Quality, TimeWindow
from thermodensity.models.drivers.tmd_resnet import PARAMETERS
from thermodensity.services.model_service import ModelService

STAMP = datetime(2025, 1, 1, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
DAY = timedelta(days=1)
VALUES = {
    "SYM-H": -6,
    "AE": 75,
    "bx_gsm": 0.46,
    "by_gsm": -0.06,
    "bz_gsm": 0.14,
    "proton_density": 7.24,
    "sw_speed": 327.75,
    "proton_temperature": 28752,
}


class SyntheticRuntime:
    version = "synthetic-no-backend"

    def availability(self):
        return None

    def bind_orbit(self, masks):
        return lambda features: self.member_samples(features, masks)

    def native_samples(self, features, members, seed, *, batch_rows):
        return np.broadcast_to(
            np.linspace(1e-12, 3e-12, members)[:, None], (members, len(features))
        )


def seed(
    root,
    *,
    missing=None,
    missing_parameter=None,
    symh_now=None,
    extra_minutes=0,
    previous_values=None,
    next_day=False,
    level=ProcessingLevel.DEFINITIVE,
    provisional=(),
):
    repo = ObservationRepository(root / "db/thermodensity.duckdb")
    minute = next(p for p in OmniProvider().products if p.product_id == "OMNI_HRO_1MIN")
    for product, start, count, step, parameters in (
        (minute, STAMP - timedelta(hours=57, minutes=8), 3429 + extra_minutes, MINUTE, VALUES),
        (DAILY_PRODUCT, STAMP - 40 * DAY, 81, DAY, {"F10.7": 120}),
    ):
        if previous_values:
            start -= step
            count += 1
        if next_day and step == DAY:
            count += 1
        window = TimeWindow(start, start + count * step)
        rows = []
        for i in range(count):
            tag = start + i * step
            for name, value in parameters.items():
                if name == missing_parameter or (name, tag) == missing:
                    continue
                if name == "SYM-H" and tag == STAMP and symh_now is not None:
                    value = symh_now
                if previous_values and tag < STAMP:
                    value = previous_values.get(name, value)
                if next_day and step == DAY and tag in (STAMP + DAY, STAMP + 41 * DAY):
                    value = 201
                rows.append(
                    Observation(
                        tag,
                        name,
                        value,
                        str(value),
                        "sfu" if step == DAY else "synthetic raw unit",
                        "synthetic test data",
                        Quality.VALID,
                        ProcessingLevel.PROVISIONAL if (name, tag) in provisional else level,
                    )
                )
        artifact = store_raw(
            root,
            product,
            "data",
            "https://example.invalid/synthetic",
            b"synthetic offline fixture",
            {},
            STAMP,
        )
        job = repo.start_job(product, window, STAMP)
        repo.complete_job(job, product, window, rows, (artifact,), STAMP, 1)
    return repo


def service(root):
    result = ModelService.from_settings(AppSettings(data_root=root))
    result.registry.get("tmd_resnet").runtime = SyntheticRuntime()
    return result


def point(**kwargs):
    return dict(
        model="tmd_resnet",
        time=STAMP,
        altitude_km=400,
        latitude=0,
        longitude=0,
        synchronize=False,
        **kwargs,
    )


def test_default_service_builds_database_inputs_and_persists_provenance(tmp_path, monkeypatch):
    seed(tmp_path)

    def no_sync(*args, **kwargs):
        pytest.fail("local-only run attempted synchronization")

    monkeypatch.setattr("thermodensity.models.drivers.tmd_resnet.httpx.Client", no_sync)
    models = service(tmp_path)
    try:
        field = models.calculate(**point())
        assert field.driver_mode.value == "database"
        assert field.density_std_kg_m3 > 0
        row = models.history.get(field.run_id)
        assert row["provider_id"] == "duckdb-omni-tmd-resnet"
        inputs = {v["parameter"]: v for v in row["inputs"]}
        assert inputs["f107"]["actual_driver_values"] == 120
        assert inputs["f107a"]["actual_driver_values"] == 120
        for name, parameter in PARAMETERS.items():
            np.testing.assert_allclose(
                inputs[name]["actual_driver_values"],
                [VALUES[parameter]] * 7,
                rtol=1e-12,
                atol=1e-12,
            )
            assert inputs[name]["source_records"][0]["observation_revision_ids"]
            if name in {"bx", "by", "bz", "sw_n", "sw_v", "sw_t"}:
                import json

                stats = json.loads(inputs[name]["method"])
                assert stats["valid_counts"] == [[1, 180, 180, 180, 180, 1260, 1440]]
            else:
                assert "sample_counts=[1,180,180,180,180,1260,1440]" in inputs[name]["method"]
        assert inputs["symh"]["driver_time_tags"][0].startswith("2025-01-01T00:00:00")
        assert inputs["bx"]["driver_time_tags"][0].startswith("2024-12-31T23:52:00")
    finally:
        models.close()


def test_orbit_minute_brackets_required_and_continuous(tmp_path, monkeypatch):
    import json

    from thermodensity.orbit.schemas import EnvironmentConfig

    seed(
        tmp_path,
        symh_now=-186,
        extra_minutes=2,
        previous_values={"F10.7": 201, "AE": 27},
        provisional=(("AE", STAMP + 2 * MINUTE),),
    )
    models = service(tmp_path)
    start = STAMP - MINUTE / 2
    end = STAMP + MINUTE + timedelta(seconds=7)
    config = EnvironmentConfig(
        kind="model",
        model="tmd_resnet",
        driver_mode="database",
        scenario="historical",
        source="synthetic offline",
        valid_start=start,
        valid_end=end + MINUTE,
        tmd_driver_interpolation="minute_linear",
    )
    runtime = models.registry.get("tmd_resnet").runtime
    # A nonlinear response detects accidental blending of encoded or output values.
    monkeypatch.setattr(
        runtime,
        "member_samples",
        lambda features, masks: np.full(
            len(masks[0]), 1e-12 * (1 + features.item(11) + features.item(18))
        ),
        raising=False,
    )
    try:
        env = models.prepare_orbit_evaluator(config, (start, end))
        assert env.breakpoints(start, end) == (STAMP, STAMP + MINUTE)
        for second, current in (
            (-30, -96),
            (0, -186),
            (7, -165),
            (59, -9),
            (60, -6),
            (61, -6),
            (67, -6),
        ):
            stamp = STAMP + timedelta(seconds=second)
            sample = env.sample(stamp, 0, 0, 400000)
            traces = json.loads(sample.drivers)
            assert traces["symh"]["value"][0] == current
            ae = 51 if second < 0 else 75
            assert traces["ae"]["value"][0] == ae
            assert traces["f107"]["value"] == (201 if second < 0 else 120)
            assert traces["f107a"]["value"] == (161 if second < 0 else 160)
            assert traces["_tmd_minute_sampling"] == {
                "left_utc": (STAMP + (second // 60) * MINUTE).isoformat(),
                "right_utc": (STAMP + ((second + 59) // 60) * MINUTE).isoformat(),
                "right_weight": second % 60 / 60,
            }
            assert sample.density_kg_m3 * 1e12 == pytest.approx(
                1 + current / 500 + np.log10(ae) / 5
            )
            assert env.sample_stage(stamp, 0, 0, 400000).density_kg_m3 == sample.density_kg_m3
            # Even equal AE values have distinct source quality. The next minute
            # contributes to the current component only if it has positive weight.
            assert ("provisional" in traces["ae"]["component_quality"][0]) == (second > 60)
        with pytest.raises(DriverError, match="SYM-H.*00:03:00"):
            models.prepare_orbit_evaluator(config, (start, end + MINUTE))
        # Through midnight the final daily anchor is STAMP itself. Beyond it,
        # the following day's 81-day centered mean needs one additional source day.
        strict = config.model_copy(
            update={
                "tmd_driver_interpolation": "linear",
                "model_options": (("current_gap", "error"),),
            }
        )
        linear = models.prepare_orbit_evaluator(strict, (start, STAMP))
        traces = json.loads(linear.sample(start, 0, 0, 400000).drivers)
        assert traces["f107"]["value"] == pytest.approx(120 + 81 / 2880)
        assert traces["f107a"]["value"] == pytest.approx(160 + 1 / 2880)
        with pytest.raises(DriverError, match="F10.7.*2025-02-11"):
            models.prepare_orbit_evaluator(strict, (start, end))
        damaged = env.config.model_dump(mode="json")
        driver = next(d for d in damaged["snapshot"] if d["name"] == "symh")
        driver["components"][0]["samples"].pop(1)
        with pytest.raises(ValueError, match="minute"):
            models.prepare_orbit_evaluator(EnvironmentConfig.model_validate(damaged), (start, end))
    finally:
        models.close()


def test_orbit_csv_tmd_all_linear_default_and_explicit_overrides(tmp_path):
    from pathlib import Path

    from thermodensity.services.orbit_service import OrbitService

    data = (Path(__file__).parents[2] / "docs/examples/tmd_resnet_orbit_synthetic.csv").read_bytes()
    models = service(tmp_path)
    try:
        orbit = OrbitService(models, tmp_path)
        for mode in (None, "tmd_minute_linear", "step", "linear"):
            payload = {"model": "tmd_resnet", "source": "synthetic fixture"}
            if mode:
                payload["interpolation"] = mode
            imported = orbit.environment_input(payload, data)
            for name, components in imported["drivers"]:
                expected = (
                    (mode or "linear")
                    if mode != "tmd_minute_linear"
                    else ("linear" if name in PARAMETERS else "step")
                )
                assert all(field["interpolation"] == expected for field in components)
        with pytest.raises(ValueError, match="tmd_minute_linear"):
            orbit.environment_input(
                dict(payload, model="nrlmsis21", interpolation="tmd_minute_linear"), data
            )
    finally:
        models.close()


@pytest.mark.parametrize(
    "parameter,tag",
    [
        ("AE", STAMP - 21 * MINUTE),
        ("F10.7", STAMP + 40 * DAY),
        ("bx_gsm", STAMP - timedelta(hours=57, minutes=8)),
    ],
)
def test_missing_minute_or_solar_day_reports_exact_gap(tmp_path, parameter, tag):
    seed(tmp_path, missing=(parameter, tag))
    models = service(tmp_path)
    try:
        with pytest.raises(DriverError) as error:
            models.calculate(**point(model_options={"current_gap": "error"}))
        assert parameter in str(error.value) and tag.isoformat() in str(error.value)
        assert models.history.list_runs()[0]["status"] == "failed"
    finally:
        models.close()


def test_cancel_before_database_query(tmp_path, monkeypatch):
    models = service(tmp_path)

    def no_read(*args, **kwargs):
        pytest.fail("cancelled operation accessed observations")

    monkeypatch.setattr("thermodensity.services.data_service.DataService.query_dataframe", no_read)
    event = Event()
    event.set()
    try:
        with operation_context(None, event), pytest.raises(SimulationCancelled):
            models.calculate(**point())
    finally:
        models.close()


def test_cli_omitted_mode_uses_database(tmp_path, monkeypatch, capsys):
    import json

    from thermodensity.app import simulation_cli
    from thermodensity.services.simulation_service import SimulationService

    seed(tmp_path)
    models = service(tmp_path)
    simulation = SimulationService(models, tmp_path)
    monkeypatch.setattr(
        simulation_cli.SimulationService, "from_config", lambda **kwargs: simulation
    )

    class Export:
        def __init__(self, history):
            self.history = history

        def export(self, fields, path, **kwargs):
            assert fields[0].driver_mode.value == "database"
            assert fields[0].request.driver_interpolation == "linear"
            path.mkdir(parents=True, exist_ok=True)
            (path / "summary.json").write_text(json.dumps({"map_warnings": []}))
            return path

    monkeypatch.setattr(simulation_cli, "GridExportService", Export)
    monkeypatch.setattr(
        "sys.argv",
        [
            "thermodensity-grid",
            "--model",
            "tmd_resnet",
            "--time",
            STAMP.isoformat(),
            "--altitude",
            "400",
            "--local-only",
            "--data-root",
            str(tmp_path),
            "--resolution",
            "5",
        ],
    )
    try:
        assert simulation_cli.main() == 0
        assert "task_id" in json.loads(capsys.readouterr().out)
    finally:
        models.close()


@pytest.mark.parametrize("sampling", ["step", "minute_linear", "linear"])
def test_orbit_frozen_database_replay(tmp_path, orbit_request, monkeypatch, sampling):
    import json

    from thermodensity.services.orbit_service import OrbitService

    seed(
        tmp_path,
        symh_now=-186,
        extra_minutes=int(sampling != "step"),
        next_day=sampling == "linear",
        missing=("by_gsm", STAMP - timedelta(minutes=8)),
        provisional=(
            ("SYM-H", STAMP - timedelta(hours=57)),
            ("bx_gsm", STAMP - timedelta(hours=57, minutes=8)),
            ("F10.7", STAMP - 40 * DAY),
            ("F10.7", STAMP + DAY),
            ("F10.7", STAMP + 41 * DAY),
        ),
    )
    models = service(tmp_path)
    masks_seen = []
    features_seen = []

    def members(features, masks):
        assert features.shape == (1, 67)
        assert len(masks) == 7 and len(masks[0]) == 30
        masks_seen.append(masks)
        features_seen.append(features.copy())
        return np.linspace(1e-12, 3e-12, len(masks[0]))

    monkeypatch.setattr(
        models.registry.get("tmd_resnet").runtime, "member_samples", members, raising=False
    )
    try:
        service_orbit = OrbitService(models, tmp_path)
        payload = orbit_request.model_dump(mode="json")
        payload.update(end="2025-01-01T00:00:30Z", stop_altitude_km=300, output_step_s=15)
        payload["forces"]["drag"] = True
        payload["environment"] = dict(
            kind="model",
            model="tmd_resnet",
            driver_mode="database",
            scenario="historical",
            source="synthetic offline",
            valid_start=STAMP.isoformat(),
            valid_end=payload["end"],
        )
        if sampling != "linear":
            payload["environment"]["tmd_driver_interpolation"] = sampling
        if sampling == "linear":
            # Sampling complete inputs linearly cannot override a strict gap policy.
            payload["environment"]["model_options"] = [["current_gap", "error"]]
            with pytest.raises(DriverError, match="by_gsm"):
                service_orbit.preflight(payload)
            del payload["environment"]["model_options"]
        run = service_orbit.run(payload, Event(), lambda _: None)
        assert run["manifest"]["status"] == "completed"
        assert len(masks_seen) > 3 and all(x is masks_seen[0] for x in masks_seen)
        # SYM-H changes from -186 to -6, its 0–3 h mean from -6 to -7.
        # Check the actual features passed to every trial stage as well as saved points.
        assert len(features_seen) == run["manifest"]["diagnostics"]["model_calls"] + 1
        for row in features_seen:
            if sampling == "step":
                mean = -6 if row[0, 0] == 0 else -7
                assert row[0, 12] == np.float32(mean / 500)
            else:
                # Recover elapsed minutes from sin(2π UT/24h) on this short arc.
                f = np.arcsin(float(row[0, 0])) * 1440 / (2 * np.pi)
                np.testing.assert_allclose(
                    row[0, 11:13] * 500, [-186 + 180 * f, -6 - f], rtol=2e-7, atol=1e-6
                )
                if sampling == "linear":
                    np.testing.assert_allclose(
                        row[0, 9:11],
                        np.log10([120 + 81 * f / 1440, 121 + f / 1440]) / 3,
                        rtol=1e-7,
                        atol=0,
                    )
        columns = service_orbit.store.read(run["run_id"])["columns"]
        np.testing.assert_allclose(columns["density_kg_m3"], 2e-12)
        np.testing.assert_allclose(
            columns["density_std_kg_m3"], np.std(np.linspace(1e-12, 3e-12, 30))
        )
        assert min(columns["drag_acceleration_m_s2"]) > 0
        histories = [json.loads(row)["symh"]["value"] for row in columns["drivers_json"]]
        assert [v[:2] for v in histories] == (
            [[-186, -6], [-186, -7], [-186, -7]]
            if sampling == "step"
            else [[-186, -6], [-141, -6.25], [-96, -6.5]]
        )
        points = [json.loads(row) for row in columns["drivers_json"]]
        for driver in ("symh", "bx"):
            flags = points[0][driver]["component_quality"]
            assert ["provisional" in q for q in flags] == [False] * 6 + [True]
            assert ["provisional" in p[driver]["quality"] for p in points] == [
                True,
                sampling != "step",
                sampling != "step",
            ]
            assert all(p[driver]["quality_scope"] == "point" for p in points)
            assert f"{driver} 驱动：临时" in run["manifest"]["warnings"]
        for name in PARAMETERS:
            assert ("time_linear" in points[1][name]["quality"]) == (sampling != "step")
        for name in ("f107", "f107a"):
            assert ("time_linear" in points[1][name]["quality"]) == (sampling == "linear")
        if sampling == "linear":
            assert "provisional" in points[1]["f107"]["quality"]
            assert points[1]["f107a"]["quality_scope"] == "point"
            assert points[2]["f107"]["value"] == pytest.approx(120 + 81 / 2880)
            assert points[2]["f107a"]["value"] == pytest.approx(121 + 1 / 2880)
            assert points[2]["_tmd_solar_sampling"] == {
                "left_utc": STAMP.isoformat(),
                "right_utc": (STAMP + DAY).isoformat(),
                "right_weight": 1 / 2880,
            }
        assert "provisional" in points[0]["f107a"]["quality"]
        assert "provisional" not in points[0]["f107"]["quality"]
        # A derived current may use a bracket outside its one-minute window.
        # Keep the window evidence and never copy its flag to each component.
        assert "by 驱动：插值" in run["manifest"]["warnings"]
        for row in points:
            assert row["by"]["quality_scope"] == "window"
            assert "interpolated" in row["by"]["quality"]
            assert "component_quality" not in row["by"]
        snapshot = json.loads(
            (service_orbit.store.directory(run["run_id"]) / "environment_snapshot.json").read_text()
        )
        assert snapshot["sampling"]["mc_seed"] == 0
        assert snapshot["sampling"]["runtime"] == SyntheticRuntime.version
        frozen = snapshot["environment_snapshot"]
        assert frozen["tmd_driver_interpolation"] == sampling
        for driver in frozen["snapshot"]:
            for component in driver["components"]:
                minute = driver["name"] in PARAMETERS
                linear = sampling == "linear" or (sampling == "minute_linear" and minute)
                assert component["interpolation"] == ("linear" if linear else "step")
                if sampling != "step":
                    assert len(component["samples"]) == 2
                if linear and not minute:
                    assert component["samples"][-1][0] == "2025-01-02T00:00:00Z"
        replay = service_orbit.rerun_payload(run["run_id"])
        monkeypatch.setattr(
            models, "resolve_drivers", lambda *a, **kw: pytest.fail("reread database")
        )
        if sampling == "step":
            # Snapshots saved before the new field existed must keep the exact old boundaries.
            from thermodensity.orbit.schemas import EnvironmentConfig

            del frozen["tmd_driver_interpolation"]
            legacy = models.prepare_orbit_evaluator(
                EnvironmentConfig.model_validate(frozen), (STAMP, STAMP + MINUTE / 2)
            )
            assert (
                legacy.sample(STAMP + MINUTE / 2, 0, 0, 400000).drivers
                == columns["drivers_json"][-1]
            )
        second = service_orbit.run(replay, Event(), lambda _: None, frozen_run_id=run["run_id"])
        assert service_orbit.results(second["run_id"])["columns"]["drivers_json"] == list(
            columns["drivers_json"]
        )
        monkeypatch.setattr(models.registry.get("tmd_resnet").runtime, "version", "changed")
        with pytest.raises(ValueError, match="sampling or backend"):
            service_orbit.run(replay, Event(), lambda _: None, frozen_run_id=run["run_id"])
        assert masks_seen[-1] is not masks_seen[0]
        np.testing.assert_array_equal(masks_seen[-1][0], masks_seen[0][0])
        np.testing.assert_array_equal(
            service_orbit.store.read(second["run_id"])["columns"]["position_gcrs_m"],
            columns["position_gcrs_m"],
        )
    finally:
        models.close()


@pytest.mark.parametrize(
    "missing, symh",
    [("AE", -220), ("SYM-H", -220), ("AE", 99999), ("AE", VALUES["SYM-H"])],
)
def test_filling_later_field_refreshes_earlier_field_in_same_snapshot(
    tmp_path, monkeypatch, missing, symh
):
    import httpx

    if missing == "SYM-H":
        monkeypatch.setattr(
            "thermodensity.models.drivers.tmd_resnet.PARAMETERS",
            dict(reversed(PARAMETERS.items())),
        )
    seed(tmp_path, missing=(missing, STAMP), level=ProcessingLevel.UNKNOWN)
    calls = []
    real_client = httpx.Client

    def api(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/info"):
            return httpx.Response(
                200,
                json={
                    "status": {"code": 1200},
                    "startDate": STAMP.isoformat(),
                    "stopDate": (STAMP + MINUTE).isoformat(),
                    "parameters": [{"name": "Time", "type": "isotime"}]
                    + [
                        {"name": name, "type": "double", "fill": "99999", "units": "nT"}
                        for name in ("AE_INDEX", "SYM_H")
                    ],
                },
            )
        assert request.url.params["time.min"] == "2025-01-01T00:00:00Z"
        return httpx.Response(200, text=f"2025-01-01T00:00:00Z,235,{symh}\n")

    monkeypatch.setattr(
        "thermodensity.models.drivers.tmd_resnet.httpx.Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(api), **kwargs),
    )
    models = service(tmp_path)
    try:
        if symh == 99999:
            # The newer product withdrew an earlier field. Do not fall back
            # silently to an old valid observation or start another download.
            with pytest.raises(DriverError, match="missing 1 SYM-H"):
                models.calculate(**(point() | {"synchronize": True}))
            assert len(calls) == 2
            return
        traces = []
        for _ in range(2):
            field = models.calculate(**(point() | {"synchronize": True}))
            row = models.history.get(field.run_id)
            current = {p["parameter"]: p for p in row["inputs"] if p["parameter"] in ("ae", "symh")}
            assert current["ae"]["actual_driver_values"][0] == 235
            assert current["symh"]["actual_driver_values"][0] == symh
            traces.append({k: v["source_records"] for k, v in current.items()})
        assert traces[0] == traces[1]
        assert len(calls) == 2
    finally:
        models.close()


def test_density_interpolates_like_orbit_and_records_independent_gap_policy(tmp_path, monkeypatch):
    import json

    from thermodensity.orbit.schemas import EnvironmentConfig

    # Missing delayed By at the right minute. Both valid neighbours are local.
    seed(
        tmp_path,
        symh_now=-186,
        extra_minutes=2,
        next_day=True,
        missing=("by_gsm", STAMP - 7 * MINUTE),
    )
    models = service(tmp_path)
    args = point()
    args["time"] = STAMP + MINUTE / 2
    runtime = models.registry.get("tmd_resnet").runtime
    monkeypatch.setattr(
        runtime,
        "member_samples",
        lambda features, masks: np.full(len(masks[0]), 2e-12),
        raising=False,
    )
    try:
        for mode, current, history, solar, average in (
            ("step", -186, -7, 120, 121),
            ("minute_linear", -96, -6.5, 120, 121),
            (None, -96, -6.5, 120 + 81 / 2880, 121 + 1 / 2880),
            ("linear", -96, -6.5, 120 + 81 / 2880, 121 + 1 / 2880),
        ):
            if mode is None:
                field = models.calculate(**args)
            else:
                field = models.calculate(**args, driver_interpolation=mode)
            row = models.history.get(field.run_id)
            assert row["request"]["driver_interpolation"] == (mode or "linear")
            inputs = {v["parameter"]: v for v in row["inputs"]}
            assert inputs["symh"]["actual_driver_values"][:2] == [current, history]
            assert inputs["f107"]["actual_driver_values"] == pytest.approx(solar)
            assert inputs["f107a"]["actual_driver_values"] == pytest.approx(average)
            config = EnvironmentConfig(
                kind="model",
                model="tmd_resnet",
                driver_mode="database",
                scenario="historical",
                source="synthetic offline",
                valid_start=STAMP,
                valid_end=STAMP + MINUTE,
                **({"tmd_driver_interpolation": mode} if mode else {}),
            )
            environment = models.prepare_orbit_evaluator(config, (STAMP, STAMP + MINUTE))
            orbit = json.loads(environment.sample(args["time"], 0, 0, 400000).drivers)
            for name, entry in inputs.items():
                np.testing.assert_allclose(entry["actual_driver_values"], orbit[name]["value"])
            stats = json.loads(inputs["by"]["method"])
            if mode != "step":
                assert stats["current_gap_policy"] == "linear"
                assert len(stats["current_interpolations"]) == 1
                assert stats["time_sampling"]["brackets"][0]["right_weight"] == 0.5
                assert field.calculation_metadata["minute_screening"]["by"][
                    "interpolated_model_times_utc"
                ] == [args["time"].isoformat()]
        with pytest.raises(DriverError, match="by_gsm"):
            models.calculate(
                **args, driver_interpolation="linear", model_options={"current_gap": "error"}
            )
    finally:
        models.close()


def test_density_only_reads_successors_needed_for_sampling(tmp_path):
    seed(tmp_path)
    models = service(tmp_path)
    args = point()
    args["time"] = STAMP + timedelta(microseconds=1)
    try:
        with pytest.raises(DriverError, match="SYM-H.*00:01:00"):
            models.calculate(**args, driver_interpolation="minute_linear")
        with pytest.raises(DriverError, match="F10.7.*2025-02-11"):
            models.calculate(**args)
        assert models.calculate(**args, driver_interpolation="step").density_kg_m3 > 0
    finally:
        models.close()
