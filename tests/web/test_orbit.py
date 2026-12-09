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
    code, job = client.post(
        "/api/orbit/compare", {"a": run_id, "b": run_id, "mode": "same_trajectory"}
    )
    same = wait_job(client, job["id"])
    assert same["result"]["maximum_density_difference_kg_m3"] == 0
    assert client.get(f"/api/orbit/sample?run_id={run_id}&at_s=601")[1]["time_error_s"] == -1
    assert client.get(f"/api/orbit/sample?run_id={run_id}&at_s=-1")[0] == 400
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
        } <= set(archive.namelist())
    assert client.get("/api/orbit/trajectory?run_id=../bad")[0] == 400
    assert client.get(f"/api/orbit/trajectory?run_id={run_id}&budget=1")[0] == 400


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
