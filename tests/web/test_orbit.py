"""Orbit HTTP workflow against isolated data, with no real atmospheric kernels."""

import json
import time
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen

from conftest import wait_job
from PIL import Image


def payload():
    data = json.loads(
        (Path(__file__).parents[1] / "fixtures/orbit/synthetic_request.json").read_text()
    )
    data["end"] = "2025-01-01T00:10:23Z"
    data["forces"]["drag"] = True
    return data


def test_orbit_offline_geography_assets(console_factory):
    console = console_factory()
    status, _, page = console.client.get_raw("/")
    assert status == 200
    assert page.index("/static/orbit-earth.js") < page.index("/static/orbit.js")
    assert page.index("/static/orbit-plots.js") < page.index("/static/orbit.js")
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
    from zipfile import ZipFile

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
    for value in ("nan", "-1", "624"):
        assert client.get(f"/api/orbit/track-window?run_id={run_id}&at_s={value}")[0] == 400
    assert client.get("/api/orbit/compare-window?window_id=expired&index=0")[0] == 400
