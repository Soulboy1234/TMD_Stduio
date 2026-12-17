"""Orbit HTTP workflow against isolated data, with no real atmospheric kernels."""

import json
import time
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4
from zipfile import ZipFile

import pytest
from conftest import ExampleAdapter, wait_job
from PIL import Image


def payload():
    data = json.loads(
        (Path(__file__).parents[1] / "fixtures/orbit/synthetic_request.json").read_text()
    )
    data["end"] = "2025-01-01T00:10:23Z"
    data["forces"]["drag"] = True
    return data


@pytest.fixture
def forecast_console(console_factory):
    """A synthetic provider and kernel, never a real forecast or a network source."""
    adapter = ExampleAdapter("synthetic", delay=0)
    adapter.metadata = replace(adapter.metadata, orbit_supported=True, orbit_driver_cadence_s=3600)
    return console_factory(adapters=[adapter])


def forecast_request(mode):
    data = payload()
    data["end"] = "2025-01-01T00:00:30Z"
    data["environment"].update(
        kind="model",
        model="synthetic",
        density_kg_m3=None,
        driver_mode=mode,
        scenario="forecast",
        issued_at="2024-12-31T18:00:00Z",
        source="synthetic HTTP driver fixture",
    )
    return data


def orbit_job(client, endpoint, data):
    code, job = client.post(f"/api/orbit/{endpoint}", data)
    assert code == 202, job
    return wait_job(client, job["id"])


@pytest.mark.parametrize("mode", ["database", "automatic"])
@pytest.mark.parametrize("endpoint", ["validate", "run"])
def test_period_forecast_fails_before_resolution_and_history(forecast_console, mode, endpoint):
    client = forecast_console.client
    job = orbit_job(client, endpoint, forecast_request(mode))
    assert job["status"] == "failed", job
    assert all(term in job["error"] for term in ("forecast", "签发", "Manual"))
    assert forecast_console.state.workspace.simulation.models.resolver.modes == []
    assert client.get("/api/orbit/history")[1]["runs"] == []


def test_manual_forecast_preserves_upload_and_rejects_synthetic_defaults(forecast_console):
    import base64

    client = forecast_console.client
    data = forecast_request("manual")
    csv = b"time_utc,flux (sfu)\n2025-01-01T00:00:00Z,120\n2025-01-01T00:00:30Z,140\n"
    code, uploaded = client.post(
        "/api/orbit/environment-import",
        {
            "model": "synthetic",
            "content_base64": base64.b64encode(csv).decode(),
            "source": data["environment"]["source"],
            "interpolation": "step",
        },
    )
    assert code == 200, uploaded
    data["environment"]["drivers"] = uploaded["drivers"]
    job = orbit_job(client, "run", data)
    assert job["status"] == "completed", job
    run_id = job["result"]["run_id"]
    saved = client.get(f"/api/orbit/request?run_id={run_id}")[1]["environment"]
    assert saved["scenario"] == "forecast" and saved["driver_mode"] == "manual"
    assert saved["issued_at"].startswith("2024-12-31T18:00:00")
    assert dict(saved["drivers"])["flux"][0]["file_sha256"] == sha256(csv).hexdigest()
    dict(data["environment"]["drivers"])["flux"][0]["source"] = "合成假设，可编辑"
    rejected = orbit_job(client, "run", data)
    assert rejected["status"] == "failed" and "合成默认驱动" in rejected["error"]
    assert [r["run_id"] for r in client.get("/api/orbit/history")[1]["runs"]] == [run_id]


def test_disabled_model_blocks_frozen_computation_only(forecast_console):
    client = forecast_console.client
    data = forecast_request("database")
    data["environment"].update(issued_at=None, scenario="historical")
    run = orbit_job(client, "run", data)
    assert run["status"] == "completed", run
    run_id = run["result"]["run_id"]
    pair = {"a": run_id, "b": run_id}
    models = forecast_console.state.workspace.simulation.models
    calls = models.registry.get("synthetic").calls
    forecast_console.state.preferences.set_enabled("models", "synthetic", False)
    for route, body in (
        ("rerun", {"run_id": run_id}),
        ("compare", {**pair, "mode": "same_trajectory"}),
    ):
        job = orbit_job(client, route, body)
        assert job["status"] == "failed" and "启用" in job["error"], job
    assert orbit_job(client, "compare", pair)["status"] == "completed"
    assert models.registry.get("synthetic").calls == calls
    assert [r["run_id"] for r in client.get("/api/orbit/history")[1]["runs"]] == [run_id]
    forecast_console.state.preferences.set_enabled("models", "synthetic", True)
    assert orbit_job(client, "rerun", {"run_id": run_id})["status"] == "completed"


def legacy_forecast(forecast_console, mode):
    """Model an old forecast in a separate fixture, preserving the historical control."""
    from thermodensity.services.orbit_store import write_json

    client, service = forecast_console.client, forecast_console.state.workspace.orbit
    request = forecast_request(mode)
    issued = request["environment"].pop("issued_at")
    request["environment"]["scenario"] = "historical"
    control = orbit_job(client, "run", request)
    assert control["status"] == "completed", control
    manifest = control["result"]["manifest"]
    control_id = manifest["run_id"]
    original = service.store.directory(control_id)
    run_id = str(uuid4())
    directory = service.store.directory(run_id)
    directory.mkdir()
    manifest.update(run_id=run_id, scenario="forecast")
    for name in manifest["sha256"]:
        data = (original / name).read_bytes()
        if name in {"request.json", "environment_snapshot.json"}:
            content = json.loads(data)
            key = "environment" if name == "request.json" else "environment_snapshot"
            content[key].update(scenario="forecast", issued_at=issued)
            data = json.dumps(content).encode()
        (directory / name).write_bytes(data)
        manifest["sha256"][name] = sha256(data).hexdigest()
    write_json(directory / "manifest.json", manifest)
    service.store.repository.record(manifest)
    return control_id, run_id


@pytest.mark.parametrize("mode", ["database", "automatic"])
def test_legacy_forecast_is_readable_and_exportable_but_cannot_recompute(forecast_console, mode):
    client, service = forecast_console.client, forecast_console.state.workspace.orbit
    control_id, run_id = legacy_forecast(forecast_console, mode)
    directory = service.store.directory(run_id)
    before = {path: path.read_bytes() for path in directory.iterdir()}
    code, saved = client.get(f"/api/orbit/request?run_id={run_id}")
    assert code == 200 and saved["environment"]["issued_at"] == "2024-12-31T18:00:00Z"
    assert saved["environment"]["snapshot"]
    code, normalized = client.post("/api/orbit/normalize", saved)
    assert code == 200 and normalized["environment"]["snapshot"] == saved["environment"]["snapshot"]
    assert normalized["environment"]["scenario"] == "forecast"
    code, view = client.get(f"/api/orbit/trajectory?run_id={run_id}&budget=auto")
    assert code == 200 and view["manifest"]["scenario"] == "forecast"
    _, historical = client.get(f"/api/orbit/trajectory?run_id={control_id}&budget=auto")
    assert view["columns"]["density_kg_m3"] == historical["columns"]["density_kg_m3"]
    exported = orbit_job(client, "export", {"run_id": run_id})
    assert exported["status"] == "completed", exported
    with ZipFile(service.download(run_id, exported["result"]["export_id"])) as archive:
        for name in view["manifest"]["sha256"]:
            assert archive.read(name) == before[directory / name]
    pair = {"a": run_id, "b": control_id}
    assert orbit_job(client, "compare", pair)["status"] == "completed"
    jobs = [
        orbit_job(client, "rerun", {"run_id": run_id}),
        orbit_job(client, "compare", {**pair, "mode": "same_trajectory"}),
    ]
    assert [job["status"] for job in jobs] == ["failed", "failed"]
    for job in jobs:
        assert "签发" in job["error"]
    assert len(client.get("/api/orbit/history")[1]["runs"]) == 2
    for path, data in before.items():
        assert path.read_bytes() == data


def test_orbit_offline_geography_assets(console_factory):
    console = console_factory()
    status, _, page = console.client.get_raw("/")
    assert status == 200
    assert page.index("/static/orbit-earth.js") < page.index("/static/orbit.js")
    assert (
        page.index("/static/orbit-plots.js")
        < page.index("/static/orbit-results.js")
        < page.index("/static/orbit.js")
    )
    assert page.index("/static/orbit-comparison.js") < page.index("/static/orbit.js")
    assert page.index("/static/orbit-comparison-3d.js") < page.index("/static/orbit-comparison.js")
    assert page.count("<select data-orbit-run") == 3
    assert "轨道演化比较" in page and 'id="orbit-reference-source"' in page
    status, content_type, asset = console.client.get_raw("/static/orbit-coastlines.geojson")
    assert status == 200 and "json" in content_type
    data = json.loads(asset)
    assert data["geometry"]["type"] == "MultiLineString"
    assert data["properties"]["source"] == "Natural Earth 1:110m coastline"
    assert len(data["geometry"]["coordinates"]) == 134
    status, _, script = console.client.get_raw("/static/orbit-earth.js")
    assert status == 200 and "OrbitEarth" in script
    status, _, script = console.client.get_raw("/static/orbit-plots.js")
    assert status == 200 and "createCharts" in script and "groundMarkup" in script
    status, _, script = console.client.get_raw("/static/orbit-results.js")
    assert status == 200 and "OrbitResults" in script
    status, _, script = console.client.get_raw("/static/orbit-comparison.js")
    assert status == 200 and "OrbitComparison" in script
    status, _, script = console.client.get_raw("/static/orbit-comparison-3d.js")
    assert status == 200 and "OrbitComparison3D" in script


def test_orbit_natural_color_texture_is_offline_and_traced(console_factory):
    console = console_factory()
    status, _, record = console.client.get_raw("/static/earth-natural-color.source.json")
    assert status == 200
    provenance = json.loads(record)
    with urlopen(console.client.base + "/static/" + provenance["asset"], timeout=5) as response:
        assert response.headers.get_content_type() == "image/jpeg"
        data = response.read()
    assert len(data) == provenance["bytes"] < 500_000
    assert sha256(data).hexdigest() == provenance["sha256"]
    with Image.open(BytesIO(data)) as image:
        assert image.size == tuple(provenance["size"]) == (2048, 1024)

        # Independent landmarks: Pacific is blue; Sahara is sandy, not ocean.
        def pixel(longitude, latitude):
            return image.getpixel(
                (round((longitude + 180) / 360 * 2048), round((90 - latitude) / 180 * 1024))
            )

        red, green, blue = pixel(-140, 0)
        assert blue > red * 2 and blue > green
        red, green, blue = pixel(15, 25)
        assert red > green > blue
    assert provenance["modifications"].startswith("None")
    assert provenance["source_url"].startswith("https://assets.science.nasa.gov/")


def test_orbit_http_run_history_compare_and_export(console_factory):
    console = console_factory()
    client = console.client
    code, options = client.get("/api/orbit/options")
    assert code == 200
    assert all(not model["enabled"] for model in options["models"])
    code, converted = client.post("/api/orbit/convert", payload())
    assert code == 200 and len(converted["gcrs_si"]) == 6
    code, job = client.post("/api/orbit/validate", payload())
    assert code == 202, job
    checked = wait_job(client, job["id"])
    assert checked["result"]["allowed"], checked
    code, job = client.post("/api/orbit/run", payload())
    assert code == 202
    finished = wait_job(client, job["id"])
    assert finished["status"] == "completed", finished
    run_id = finished["result"]["run_id"]
    code, result = client.get(f"/api/orbit/trajectory?run_id={run_id}&budget=2")
    assert code == 200, result
    assert result["total"] == 3 and len(result["columns"]["elapsed_s"]) == 2
    assert client.get("/api/orbit/history")[1]["runs"][0]["run_id"] == run_id
    code, job = client.post("/api/orbit/compare", {"a": run_id, "b": run_id})
    compared = wait_job(client, job["id"])
    assert compared["result"]["maximum_distance_m"] == 0
    assert compared["result"]["columns"]["time_utc"][0].startswith("2025-")
    assert compared["result"]["metrics"]["difference_altitude_m"]["maximum_absolute"] == 0
    assert compared["result"]["columns"]["a_longitude_deg"]
    assert len(compared["result"]["quantities"]) == 28
    assert "a_drag_work_j_kg" in compared["result"]["columns"]
    assert compared["result"]["ground_tracks"]["a"]["source_count"] > 0
    assert compared["result"]["spatial_tracks"]["a"]["frame"] == "ITRS / WGS84"
    assert len(compared["result"]["columns"]["a_position_itrs_m"][0]) == 3
    assert "averages" in compared["result"]
    code, raw_window = client.get(
        "/api/orbit/compare-window?window_id=" + compared["result"]["track_window_id"] + "&index=0"
    )
    assert code == 200
    assert raw_window["total"] == compared["result"]["shared_samples"]
    assert raw_window["columns"]["time_utc"][0] == compared["result"]["start_utc"]
    url = "/api/orbit/track-points?window_id=" + compared["result"]["track_window_id"]
    code, points = client.get(url + "&offset=1")
    assert code == 200 and points["total"] == raw_window["total"]
    assert points["columns"]["a_position_itrs_m"] == raw_window["columns"]["a_position_itrs_m"][1:]
    assert points["columns"]["b_latitude_deg"] == raw_window["columns"]["b_latitude_deg"][1:]
    assert client.get(url + "&offset=-1")[0] == 400
    assert client.get(url + "&run_id=" + run_id)[0] == 400
    import base64

    source = result["columns"]
    stamp = source["time_utc"][0]
    content = "time_utc,longitude_deg,latitude_deg,altitude_m\n" + (
        f"{stamp},{source['longitude_deg'][0]},{source['latitude_deg'][0]},"
        f"{source['altitude_m'][0]}\n"
    )
    code, job = client.post(
        "/api/orbit/compare",
        {
            "a": run_id,
            "b": run_id,
            "mode": "evolution",
            "reference": {
                "content_base64": base64.b64encode(content.encode()).decode(),
                "source": "synthetic HTTP reference, not observations",
                "kind": "synthetic",
            },
        },
    )
    assert code == 202
    evaluated = wait_job(client, job["id"])
    assert evaluated["status"] == "completed", evaluated
    assert evaluated["result"]["reference"]["kind"] == "synthetic"
    assert evaluated["result"]["metrics"]["a_reference_distance_m"]["rmse"] == 0
    assert evaluated["result"]["shared_samples"] == 1
    code, job = client.post(
        "/api/orbit/compare", {"a": run_id, "b": run_id, "mode": "same_trajectory"}
    )
    same = wait_job(client, job["id"])
    assert same["result"]["maximum_density_difference_kg_m3"] == 0
    assert client.get(f"/api/orbit/sample?run_id={run_id}&at_s=601")[1]["time_error_s"] == -1
    assert client.get(f"/api/orbit/sample?run_id={run_id}&at_s=-1")[0] == 400
    code, job = client.post("/api/orbit/context", {"run_id": run_id})
    assert code == 202
    context = wait_job(client, job["id"])
    assert context["status"] == "completed", context
    assert context["result"]["missing"] == ["AE", "SYM-H", "F10.7"]
    assert context["result"]["end_utc"] == finished["result"]["manifest"]["actual_end"]
    code, job = client.post("/api/orbit/averages", {"run_id": run_id})
    assert code == 202
    averages = wait_job(client, job["id"])
    assert averages["status"] == "completed", averages
    assert averages["result"]["complete_count"] == 0
    assert averages["result"]["source_count"] == 3
    assert averages["result"]["rows"][0]["mean_density_kg_m3"] == 4e-12
    code, job = client.post("/api/orbit/export", {"run_id": run_id})
    exported = wait_job(client, job["id"])
    assert exported["status"] == "completed", exported
    path = console.state.workspace.orbit.download(run_id, exported["result"]["export_id"])
    with ZipFile(path) as archive:
        assert {
            "trajectory.nc",
            "trajectory.csv",
            "trajectory.csv.metadata.json",
            "request.json",
            "orbit.png",
            "orbit_averages.json",
        } <= set(archive.namelist())
    assert client.get("/api/orbit/trajectory?run_id=../bad")[0] == 400
    assert client.get(f"/api/orbit/trajectory?run_id={run_id}&budget=1")[0] == 400


def test_orbit_context_reads_isolated_observations_and_exports_full_data(console_factory):
    from datetime import timedelta

    from thermodensity.data.ingestion.archive import store_raw
    from thermodensity.data.types import Observation, ProcessingLevel, Product, Quality, TimeWindow
    from thermodensity.orbit.time_system import utc

    console = console_factory()
    workspace, client = console.state.workspace, console.client
    start = utc("2025-01-01T00:00:00Z")
    window = TimeWindow(start, start + timedelta(minutes=11))
    product = Product("offline-fixture", "context", 60, ("AE", "SYM-H", "F10.7"), timedelta(days=1))
    repository = workspace.data.repository
    job_id = repository.start_job(product, window, start)
    artifact = store_raw(
        workspace.settings.data_root,
        product,
        "data",
        "https://example.test/synthetic-context-fixture",
        b"synthetic offline context; not actual observations",
        {},
        start,
    )
    rows = tuple(
        Observation(
            start + timedelta(minutes=i),
            name,
            value + i,
            str(value + i),
            unit,
            "identity",
            Quality.VALID,
            ProcessingLevel.DEFINITIVE,
            "fixture-v1",
        )
        for name, value, unit in (("AE", 200, "nT"), ("SYM-H", -100, "nT"), ("F10.7", 150, "sfu"))
        for i in (0, 1, 10)
    )
    repository.complete_job(job_id, product, window, rows, (artifact,), window.end, 1)
    _, job = client.post("/api/orbit/run", payload())
    result = wait_job(client, job["id"])
    run_id = result["result"]["run_id"]
    for download in (False, True):
        code, job = client.post("/api/orbit/context", {"run_id": run_id, "download": download})
        assert code == 202
        result = wait_job(client, job["id"])
        assert result["status"] == "completed", result
        context = result["result"]
        assert context["download"] is download and context["missing"] == []
        assert len(context["series"]) == 3
        sym = next(s for s in context["series"] if s["parameter"] == "SYM-H")
        assert [p["value"] for p in sym["points"]] == [-100, -99, -90]
        assert sym["points"][-1]["break_before"]
        assert sym["points"][-1]["file_sha256"] == artifact.sha256
        assert sym["source_urls"] == ["https://example.test/synthetic-context-fixture"]


@pytest.mark.parametrize("status", ["cancelled", "failed"])
def test_interrupted_preview_never_replaces_the_trajectory(console_factory, monkeypatch, status):
    from thermodensity.orbit.propagation import OrbitPropagator, PropagationResult

    client = console_factory().client
    propagate = OrbitPropagator.propagate

    def interrupt(self, request, environment, cancel_event, progress, sink):
        if status == "failed":
            return PropagationResult("failed", request.initial_state.epoch, "synthetic failure", {})
        cancel_event.set()
        return propagate(self, request, environment, cancel_event, progress, sink)

    monkeypatch.setattr(OrbitPropagator, "propagate", interrupt)
    job = orbit_job(client, "preview", payload())
    assert job["status"] == status and not job.get("result"), job
    if status == "failed":
        assert "synthetic failure" in job["error"]
    assert client.get("/api/orbit/history")[1]["runs"] == []


def test_orbit_cancel_busy_and_workspace_isolation(console_factory):
    console = console_factory()
    client = console.client
    data = payload()
    data["end"] = "2025-01-02T00:00:00Z"
    _, job = client.post("/api/orbit/run", data)
    assert client.post("/api/orbit/run", data)[0] == 409
    assert (
        client.post(
            "/api/workspace", {"data_root": str(console.state.settings.data_root.parent / "new")}
        )[0]
        == 409
    )
    time.sleep(0.1)
    client.post("/api/job/cancel", {"id": job["id"]})
    finished = wait_job(client, job["id"])
    assert finished["status"] == "cancelled", finished
    assert finished["result"]["manifest"]["partial"]
    run_id = finished["result"]["run_id"]
    assert client.get(f"/api/orbit/results?run_id={run_id}")[0] == 200
    assert (
        client.post(
            "/api/workspace", {"data_root": str(console.state.settings.data_root.parent / "new")}
        )[0]
        == 200
    )
    assert client.get("/api/orbit/history")[1]["runs"] == []
    assert client.get(f"/api/orbit/results?run_id={run_id}")[0] == 400


def test_environment_template_and_upload_use_model_metadata(console_factory):
    import base64

    console = console_factory()
    client = console.client
    model = console.state.workspace.simulation.models.registry.metadata()[0].model_id
    code, result = client.post(
        "/api/orbit/environment-template",
        {
            "model": model,
            "start": "2025-01-01T00:00:00Z",
            "end": "2025-01-02T00:00:00Z",
        },
    )
    assert code == 200 and "flux (sfu)" in result["content"]
    uploaded = result["content"].replace("REPLACE_WITH_VALUE", "100")
    code, imported = client.post(
        "/api/orbit/environment-import",
        {
            "model": model,
            "content_base64": base64.b64encode(uploaded.encode()).decode(),
            "source": "synthetic HTTP fixture; not observations",
            "interpolation": "step",
        },
    )
    assert code == 200, imported
    field = dict(imported["drivers"])["flux"][0]
    assert len(field["samples"]) == 2 and len(field["file_sha256"]) == 64
    code, result = client.post(
        "/api/orbit/environment-import",
        {
            "model": model,
            "content_base64": base64.b64encode(b"time_utc,flux (wrong)\n").decode(),
            "source": "synthetic",
            "interpolation": "step",
        },
    )
    assert code == 400 and "template" in result["error"]


def test_average_http_recompute_option_reaches_service(console_factory, monkeypatch):
    console = console_factory()
    code, job = console.client.post("/api/orbit/run", payload())
    assert code == 202
    run_id = wait_job(console.client, job["id"])["result"]["run_id"]
    service = console.state.workspace.orbit
    original = service.averages
    flags = []

    def averages(run_id, cancelled, *, recompute=False):
        flags.append(recompute)
        return original(run_id, cancelled, recompute=recompute)

    monkeypatch.setattr(service, "averages", averages)
    results = []
    for recompute in (False, True):
        code, job = console.client.post(
            "/api/orbit/averages", {"run_id": run_id, "recompute": recompute}
        )
        assert code == 202
        completed = wait_job(console.client, job["id"])
        assert completed["status"] == "completed", completed
        results.append(completed["result"])
    assert flags == [False, True]
    assert results[0] == results[1]


@pytest.mark.parametrize("step", [60, 30])
def test_resnet_display_preserves_dense_minute_boundaries_across_pages(console_factory, step):
    """Synthetic saved samples model ResNet's minute cadence without running a kernel."""
    from datetime import UTC, datetime, timedelta

    from thermodensity.services.orbit_store import OrbitWriter, write_json

    console = console_factory()
    run_id = str(uuid4())
    directory = console.state.workspace.orbit.store.directory(run_id)
    directory.mkdir(parents=True)
    start = datetime(2025, 1, 1, tzinfo=UTC)
    duration = 10001 * 60
    peak = duration - 30  # Off the minute grid and on the second display page.
    path = directory / "trajectory.nc"
    writer = OrbitWriter(path, start.isoformat())
    try:
        writer.append(
            [
                {
                    "time_utc": (start + timedelta(seconds=t)).isoformat(),
                    "elapsed_s": t,
                    "longitude_deg": 0,
                    "latitude_deg": 0,
                    "input_boundary": int(0 < t < duration and t % 60 == 0),
                    "position_itrs_m": [6778137, 0, 0],
                    "position_gcrs_m": [0, 6778137, 0],
                    "altitude_m": 400000,
                    "density_kg_m3": 8e-12 if t == peak else 4e-12,
                    "density_std_kg_m3": 1e-13,
                    "drag_acceleration_m_s2": 1e-6,
                    "semimajor_axis_m": 6778137,
                    "cd_area_over_mass_m2_kg": 0.044,
                }
                for t in range(0, duration + 1, step)
            ]
        )
    finally:
        writer.close()
    # Supply a complete v1 bundle so the test reaches the display budget and pagination.
    for stem in (
        "request",
        "spacecraft_snapshot",
        "environment_snapshot",
        "eop_snapshot",
        "diagnostics",
    ):
        write_json(directory / f"{stem}.json", {"fixture": "synthetic minute boundaries"})
    write_json(
        directory / "manifest.json",
        {
            "schema_version": 1,
            "run_id": run_id,
            "name": "synthetic minute boundaries",
            "model": "tmd_resnet",
            "status": "completed",
            "partial": False,
            "epoch": start.isoformat(),
            "actual_end": (start + timedelta(seconds=duration)).isoformat(),
            "created_at": start.isoformat(),
            "sha256": {f.name: sha256(f.read_bytes()).hexdigest() for f in directory.iterdir()},
        },
    )
    get = console.client.get
    url = f"/api/orbit/trajectory?run_id={run_id}"
    code, error = get(url + "&budget=3000")
    assert code == 400 and "input boundaries" in error["error"]
    assert get(url + "&budget=10001")[0] == 400

    if step == 60:
        # Five days fit in one response, even with every minute required.
        code, view = get(url + "&budget=auto&end_s=432000")
        assert code == 200, view
        assert view["columns"]["elapsed_s"] == list(range(0, 432001, 60))
        assert view["ground_track"]["source_count"] == 7201
        assert view["next_offset"] is None

    code, first = get(url + "&budget=auto")
    assert code == 200 and first["next_offset"] == 10000
    assert first["ground_track"]["source_count"] == duration // step + 1
    code, last = get(url + f"&budget=auto&offset={first['next_offset']}")
    assert code == 200 and last["next_offset"] is None
    assert last["ground_track"] is None
    times = first["columns"]["elapsed_s"] + last["columns"]["elapsed_s"]
    assert times == sorted(set(times))
    assert [t for t in times if t % 60 == 0] == list(range(0, duration + 1, 60))
    assert len(times) == (10002 if step == 60 else 13002)
    assert last["columns"]["input_boundary"][-1] == 0
    assert last["columns"]["density_std_kg_m3"][-1] == 1e-13
    if step == 30:
        assert last["columns"]["density_kg_m3"][last["columns"]["elapsed_s"].index(peak)] == 8e-12
        times = []
        for offset in (0, 10000, 20000):
            code, page = get(f"/api/orbit/track-points?run_id={run_id}&offset={offset}")
            assert code == 200 and page["total"] == duration // step + 1
            assert len(page["columns"]["elapsed_s"]) <= 10000
            times.extend(page["columns"]["elapsed_s"])
        assert times == list(range(0, duration + 1, step))


def test_recent_raw_window_bypasses_single_track_display_decimation(console_factory):
    console = console_factory()
    client = console.client
    request = payload()
    request["output_step_s"] = 1
    code, job = client.post("/api/orbit/run", request)
    assert code == 202
    run_id = wait_job(client, job["id"])["result"]["run_id"]
    code, thin = client.get(f"/api/orbit/trajectory?run_id={run_id}&budget=2")
    assert code == 200 and len(thin["columns"]["elapsed_s"]) == 2
    assert thin["columns"]["elapsed_s"][-1] == 623
    code, raw = client.get(f"/api/orbit/track-window?run_id={run_id}&at_s=623")
    assert code == 200
    assert (raw["start_index"], raw["stop_index"], raw["total"]) == (524, 624, 624)
    assert raw["columns"]["elapsed_s"] == list(range(524, 624))
    url = f"/api/orbit/track-points?run_id={run_id}"
    code, points = client.get(url)
    assert code == 200 and points["total"] == 624
    assert points["columns"]["elapsed_s"] == list(range(624))
    for field in ("longitude_deg", "latitude_deg", "position_itrs_m", "position_gcrs_m"):
        assert points["columns"][field][-100:] == raw["columns"][field]
    assert "drivers_json" not in points["columns"]
    assert client.get(url + "&offset=624")[0] == 400
    assert client.get("/api/orbit/track-points?window_id=expired")[0] == 400
    for value in ("nan", "-1", "624"):
        assert client.get(f"/api/orbit/track-window?run_id={run_id}&at_s={value}")[0] == 400
    assert client.get("/api/orbit/compare-window?window_id=expired&index=0")[0] == 400


def test_local_ingestion_and_science_rejection(console_factory):
    import base64

    client = console_factory().client
    data = b"time_utc,density_kg_m3\n2025-01-01T00:00:00Z,1e-12\n2025-01-01T00:01:00Z,2e-12"
    code, chunk = client.post(
        "/api/orbit/input-chunk", {"offset": 0, "content_base64": base64.b64encode(data).decode()}
    )
    assert code == 200 and chunk["size"] == len(data)
    result = orbit_job(
        client,
        "ingest",
        dict(
            kind="density",
            source="synthetic fixture",
            purpose="synthetic",
            satellite="TEST",
            files=[chunk],
        ),
    )
    assert result["status"] == "completed"
    assert result["result"]["count"] == 2
    request = payload()
    request["environment"] = result["result"]["environment"]
    request["end"] = "2025-01-01T00:01:00Z"
    assert orbit_job(client, "validate", request)["status"] == "completed"
    series = request["environment"]["series"]
    error = orbit_job(client, "science", dict(request=request, reference=series))
    assert error["status"] == "failed"
    assert "位置和速度" in error["error"]
    assert client.get("/api/orbit/history")[1]["runs"] == []
