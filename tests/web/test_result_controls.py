"""Original-array downloads and reversible result management, entirely offline."""

import csv
import json
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
from threading import Event
from urllib.request import urlopen
from uuid import uuid4
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest
from conftest import grid_payload, perturbation_source, wait_job

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.orbit.constants import J2, MU
from thermodensity.services.result_archive import ResultArchiveService
from thermodensity.services.result_lifecycle import ResultLifecycleService


def orbit_request():
    request = json.loads(
        (Path(__file__).parents[1] / "fixtures/orbit/synthetic_request.json").read_text()
    )
    request["end"] = "2025-01-01T00:10:00Z"
    return request


def run(client, path, payload):
    status, job = client.post(path, payload)
    assert status == 202, job
    finished = wait_job(client, job["id"])
    assert finished["status"] == "completed", finished
    return finished["result"]


def archive(client, payload):
    exported = run(client, "/api/results/export", payload)
    with urlopen(client.base + exported["download_url"], timeout=20) as response:
        assert response.headers.get_content_type() == "application/zip"
        assert "attachment" in response.headers["Content-Disposition"]
        return ZipFile(BytesIO(response.read()))


def test_select_density_group_and_remove(console_factory):
    client = console_factory().client
    section = {"end": "2025-01-01T15:00:00Z", "step_hours": 1, "fixed": 10, "resolution_deg": 5}
    for output in ("latitude_time", "longitude_time"):
        run(client, "/api/simulation", grid_payload(output=output, section=section))
    library = client.get("/api/library?kind=section")[1]
    new, old = library["results"]
    assert library["current_id"] == new["id"]
    assert (
        client.get("/api/history?offset=2")[1]["runs"] == client.get("/api/history")[1]["runs"][2:]
    )
    select = "/api/results/select"
    status, result = client.post(select, {"result_id": old["id"]})
    assert status == 200 and result["axis"] == "latitude"
    assert client.get("/api/results")[1]["axis"] == "latitude"
    assert client.get("/api/library?kind=section")[1]["current_id"] == old["id"]
    assert client.post("/api/results/delete", {"result_ids": [old["id"]]})[0] == 200
    trash = client.get("/api/results/trash")[1]["results"]
    assert len(trash) == 2
    assert all(r["group_id"] == old["id"] and r["axis"] == "latitude" for r in trash)
    assert client.post(select, {"result_id": old["id"]})[0] == 400
    assert client.get("/api/results")[1]["axis"] == "longitude"


def test_orbit_presets_height_and_independent_sun_sync_rate(console_factory):
    client = console_factory().client
    request = orbit_request()
    inclinations = []
    for template in ("circular", "polar", "sso"):
        status, result = client.post(
            "/api/orbit/initial-preset",
            {"template": template, "epoch": request["initial_state"]["epoch"]},
        )
        assert status == 200, result
        initial = result["initial_state"]
        assert initial["a_km"] == pytest.approx(6778.137)
        assert initial["e"] == 0
        inclinations.append(initial["i_deg"])
    assert inclinations[:2] == [28.5, 89]
    assert inclinations[2] == pytest.approx(97.03, abs=0.01)
    request["initial_state"].update(e=0.01, raan_deg=43, argp_deg=26, nu_deg=12)
    status, changed = client.post(
        "/api/orbit/mean-height", {"request": request, "height_km": 600, "sun_synchronous": True}
    )
    assert status == 200, changed
    initial = changed["initial_state"]
    assert initial["a_km"] == pytest.approx(6978.137)
    assert initial["e"] == pytest.approx(0.01)
    assert initial["raan_deg"] == pytest.approx(43)
    assert initial["argp_deg"] == pytest.approx(26)
    assert initial["nu_deg"] == pytest.approx(12)
    a = initial["a_km"] * 1000
    # Reconstruct the secular node rate independently from returned orbital elements.
    rate = (
        -1.5
        * J2
        * np.sqrt(MU / a**3)
        * (6378137 / a) ** 2
        * np.cos(np.deg2rad(initial["i_deg"]))
        / (1 - initial["e"] ** 2) ** 2
    )
    assert np.rad2deg(rate) * 86400 == pytest.approx(360 / 365.2422, rel=1e-12)
    request["initial_state"] = initial
    converted = client.post("/api/orbit/convert", request)[1]
    assert converted["mean_reference_height_km"] == pytest.approx(600)
    request["initial_state"] = converted["representations"]["cartesian"]
    status, cartesian = client.post(
        "/api/orbit/mean-height", {"request": request, "height_km": 500}
    )
    assert status == 200 and cartesian["initial_state"]["a_km"] == pytest.approx(6878.137)
    for h in (-1, 0, 10, 100001):
        assert client.post("/api/orbit/mean-height", {"request": request, "height_km": h})[0] == 400
    assert (
        client.post(
            "/api/orbit/mean-height",
            {"request": request, "height_km": 40000, "sun_synchronous": True},
        )[0]
        == 400
    )


@pytest.mark.parametrize(
    "kind,output,extra",
    [
        ("grid", "global_grid", {}),
        (
            "series",
            "time_series",
            {
                "series": {
                    "end": "2025-01-01T15:00:00Z",
                    "step_hours": 1,
                    "latitude": 10,
                    "longitude": 20,
                }
            },
        ),
        (
            "section",
            "latitude_time",
            {
                "section": {
                    "end": "2025-01-01T15:00:00Z",
                    "step_hours": 1,
                    "fixed": 120,
                    "resolution_deg": 5,
                }
            },
        ),
    ],
)
@pytest.mark.parametrize("reopen", [False, True])
def test_original_download_round_trip_for_every_output(
    console_factory, kind, output, extra, reopen
):
    console = console_factory()
    run(console.client, "/api/simulation", grid_payload(output=output, **extra))
    group = console.client.get(f"/api/library?kind={kind}")[1]["results"][0]
    refs = [f"{group['id']}:{model['model_id']}" for model in group["models"]]
    if reopen and kind != "grid":
        # Keep the requested group out of the initial view, with its drivers still on disk.
        run(console.client, "/api/simulation", grid_payload())
    client = console_factory(console.state.settings).client if reopen else console.client
    with archive(
        client, {"result_ids": [group["id"]], "pair": refs, "view": {"quantity": "density"}}
    ) as downloaded:
        fields = getattr(console.state, kind).fields
        for index, field in enumerate(fields, 1):
            prefix = f"result-{index}"
            data = np.load(BytesIO(downloaded.read(prefix + ".npz")), allow_pickle=False)
            np.testing.assert_array_equal(data["density_kg_m3"], field.density_kg_m3)
            assert data["density_kg_m3"].shape == field.request.shape
            rows = list(csv.DictReader(StringIO(downloaded.read(prefix + ".csv").decode())))
            assert len(rows) == field.time_utc.size
            assert rows[-1]["time_utc"] == field.time_utc.flat[-1].isoformat()
            metadata = json.loads(downloaded.read(prefix + ".json"))
            assert metadata["run_id"] == str(field.run_id)
            if kind != "grid":
                source = getattr(console.state, kind).records[index - 1]["inputs"][0]
                saved = metadata["record"]["inputs"][0]
                assert saved["driver_time_tags"] == source["driver_time_tags"]
                assert saved["actual_driver_values"] == source["actual_driver_values"]
            assert metadata["units"]["density_kg_m3"] == "kg m-3"
        derived = json.loads(downloaded.read("derived-and-drivers.json"))
        absolute = derived["comparison"]["differences"][0]
        np.testing.assert_allclose(
            absolute["values"], fields[0].density_kg_m3 - fields[1].density_kg_m3
        )
        if kind != "grid":
            assert len(derived["drivers"]) == 2
            assert len(derived["drivers"][0]["times"]) == field.request.shape[0]


def test_selected_delete_is_atomic_reversible_persistent_and_preserves_files(console_factory):
    console = console_factory()
    client = console.client
    run(client, "/api/simulation", grid_payload())
    first = client.get("/api/library?kind=grid")[1]["results"][0]
    run(client, "/api/simulation", grid_payload(time="2025-01-02T12:00:00Z"))
    second = client.get("/api/library?kind=grid")[1]["results"][0]
    ids = [m["run_id"] for m in second["models"]]
    files = {
        p: sha256(p.read_bytes()).hexdigest()
        for p in console.state.settings.data_root.rglob("*.npz")
    }
    assert files
    assert (
        client.post("/api/results/delete", {"kind": "model", "run_ids": [ids[0], str(uuid4())]})[0]
        == 400
    )
    assert client.get("/api/results/trash")[1]["results"] == []
    status, deleted = client.post("/api/results/delete", {"result_ids": [second["id"]]})
    assert status == 200 and deleted["recoverable"]
    assert [r["id"] for r in client.get("/api/library?kind=grid")[1]["results"]] == [first["id"]]
    assert {r["run_id"] for r in client.get("/api/history")[1]["runs"]}.isdisjoint(ids)
    persisted = ResultLifecycleService(console.state.settings.database_path)
    assert {r["run_id"] for r in persisted.list_trash()} == set(ids)
    for path, digest in files.items():
        assert path.exists() and sha256(path.read_bytes()).hexdigest() == digest
    status, restored = client.post("/api/results/restore", {"kind": "model", "run_ids": ids[::-1]})
    assert status == 200 and restored["restored"] == ids[::-1]
    assert client.get("/api/library?kind=grid")[1]["results"][0]["id"] == second["id"]
    assert client.get("/api/results/trash")[1]["results"] == []
    for bad in ("oops", [1], [second["id"], second["id"]]):
        assert client.post("/api/results/export", {"result_ids": bad})[0] == 400
    console.state.library.remove_runs(set(ids))
    console.state.library.clear()
    console.state.library.restore_runs(set(ids), set())
    assert len(console.state.library) == 0


def test_orbit_trash_survives_index_recovery(console_factory):
    console = console_factory()
    client = console.client
    result = run(client, "/api/orbit/run", orbit_request())
    run_id = result["run_id"]
    path = console.state.workspace.orbit.store.directory(run_id)
    files = {p.name: sha256(p.read_bytes()).hexdigest() for p in path.iterdir() if p.is_file()}
    assert client.post("/api/results/delete", {"kind": "orbit", "run_ids": [run_id]})[0] == 200
    console.state.workspace.orbit.store.recover()
    assert client.get("/api/orbit/history")[1]["runs"] == []
    assert {
        p.name: sha256(p.read_bytes()).hexdigest() for p in path.iterdir() if p.is_file()
    } == files
    path = "/api/results/restore"
    assert client.post(path, {"kind": "model", "run_ids": [run_id]})[1]["not_found"] == [run_id]
    missing = str(uuid4())
    selection = {"kind": "orbit", "run_ids": [run_id, missing, run_id]}
    status, restored = client.post(path, selection)
    assert status == 200 and restored["restored"] == [run_id]
    assert restored["duplicates"] == [run_id] and restored["not_found"] == [missing]
    status, restored = client.post(path, selection)
    assert status == 200 and restored["restored"] == []
    assert restored["already_active"] == [run_id]
    assert client.get("/api/orbit/history")[1]["runs"][0]["run_id"] == run_id


def test_download_cancellation_and_observation_rows_not_truncated(console_factory):
    console = console_factory()
    run(console.client, "/api/simulation", grid_payload())
    service = ResultArchiveService(console.state.settings.data_root)
    cancelled = Event()
    cancelled.set()
    with pytest.raises(SimulationCancelled):
        service.export(console.state.grid.fields, console.state.grid.records, cancelled)
    assert list(service.root.iterdir()) == []
    records = pd.DataFrame(
        {
            "time_utc": ["2025-01-01T12:00:00Z"] * 1101,
            "value": range(1101),
            "unit": "nT",
            "source": "synthetic-test-only",
        }
    )
    with pytest.raises(SimulationCancelled):
        service.export_observations(records, cancelled)
    assert list(service.root.iterdir()) == []
    result = service.export_observations(records, Event())
    with ZipFile(service.download(result["download_url"].split("=")[1])) as downloaded:
        rows = list(csv.DictReader(StringIO(downloaded.read("observations.csv").decode())))
        assert len(rows) == 1101 and rows[-1]["value"] == "1100"
    assert console.client.get("/api/results/download?id=../../secret")[0] == 400


def test_download_saved_perturbation_and_misaligned_overlays(console_factory):
    console = console_factory()
    client = console.client
    options = {"end": "2025-01-01T15:00:00Z", "step_hours": 1, "latitude": 10, "longitude": 20}
    run(client, "/api/simulation", grid_payload(output="time_series", series=options))
    first = client.get("/api/library?kind=series")[1]["results"][0]
    for model in ("first", "second"):
        run(
            client,
            "/api/perturbation",
            {**perturbation_source(client, model), "model": model, "reference": {"flux": 1}},
        )
    pair = [f"{first['id']}:{model['model_id']}" for model in first["models"]]
    with archive(
        client, {"result_ids": [first["id"]], "pair": pair, "view": {"quantity": "perturbation"}}
    ) as data:
        extras = json.loads(data.read("derived-and-drivers.json"))
        assert len(extras["perturbations"]) == 2
        assert extras["comparison"]["aligned"]
        delta_a, delta_b = [np.array(p["delta_density_kg_m3"]) for p in extras["perturbations"]]
        np.testing.assert_allclose(
            extras["comparison"]["differences"][0]["values"], delta_a - delta_b
        )
        assert extras["perturbations"][0]["reference_run_id"]
    run(
        client,
        "/api/simulation",
        grid_payload(
            output="time_series",
            time="2025-01-02T12:00:00Z",
            series={**options, "end": "2025-01-02T15:00:00Z"},
        ),
    )
    second = client.get("/api/library?kind=series")[1]["results"][0]
    with archive(
        client,
        {"result_ids": [first["id"], second["id"]], "pair": [pair[0], f"{second['id']}:first"]},
    ) as data:
        comparison = json.loads(data.read("derived-and-drivers.json"))["comparison"]
        assert comparison["aligned"] is False
        assert "UTC" in comparison["reason"]
        assert comparison["differences"] == []
        assert "result-4.npz" in data.namelist()


def test_environment_download_http_and_result_fallback(console_factory):
    from thermodensity.services.desktop_data import BrowseResult

    console = console_factory()
    client = console.client
    console.state.browse_result = BrowseResult(
        pd.DataFrame(
            {
                "time_utc": ["2025-01-01T12:00:00Z"],
                "value": [3.5],
                "source": ["synthetic-test-only"],
            }
        ),
        (),
        0,
    )
    with archive(client, {"source": "browse"}) as downloaded:
        assert "synthetic-test-only" in downloaded.read("observations.csv").decode()
    run(client, "/api/simulation", grid_payload())
    run(
        client,
        "/api/simulation",
        grid_payload(
            output="time_series",
            series={
                "end": "2025-01-01T15:00:00Z",
                "step_hours": 1,
                "latitude": 10,
                "longitude": 20,
            },
        ),
    )
    group = client.get("/api/library?kind=series")[1]["results"][0]
    assert client.post("/api/results/delete", {"result_ids": [group["id"]]})[0] == 200
    assert client.get("/api/results")[1]["kind"] == "grid"
    assert console.state.last_output == "grid"


@pytest.mark.parametrize("case", ["missing", "already_active", "mixed", "repeat"])
def test_restore_classifies_each_id_after_reopen(console_factory, case):
    console = console_factory()
    run(console.client, "/api/simulation", grid_payload())
    group = console.client.get("/api/library?kind=grid")[1]["results"][0]
    first, second = [m["run_id"] for m in group["models"]]
    console.stop()
    reopened = console_factory(console.state.settings)
    client = reopened.client
    missing = str(uuid4())
    requested, changed, active, unknown, duplicates = {
        "missing": ([missing], [], [], [missing], []),
        "already_active": ([first], [], [first], [], []),
        "mixed": ([first, missing], [first], [], [missing], []),
        "repeat": ([first, first], [], [first], [], [first]),
    }[case]
    if case == "mixed":
        assert client.post("/api/results/delete", {"run_ids": [first]})[0] == 200
        assert [r["run_id"] for r in client.get("/api/history")[1]["runs"]] == [second]
    reopened.state._legacy_sample_ids[False] = [second]
    status, result = client.post("/api/results/restore", {"kind": "model", "run_ids": requested})
    assert status == 200
    assert result == {
        "kind": "model",
        "restored": changed,
        "already_active": active,
        "not_found": unknown,
        "duplicates": duplicates,
    }
    if not changed:
        assert reopened.state._legacy_sample_ids == {False: [second]}
    assert client.get("/api/results/trash")[1]["results"] == []
    assert {r["run_id"] for r in client.get("/api/history")[1]["runs"]} == {first, second}
    assert client.get("/api/library?kind=grid")[1]["current_id"] == group["id"]


def test_restore_validates_batch_and_keeps_partial_group_hidden(console_factory):
    client = console_factory().client
    run(client, "/api/simulation", grid_payload())
    group = client.get("/api/library?kind=grid")[1]["results"][0]
    first, second = [m["run_id"] for m in group["models"]]
    assert client.post("/api/results/delete", {"result_ids": [group["id"]]})[0] == 200
    path = "/api/results/restore"
    for invalid in ([first, "invalid"], [first] * 101, []):
        assert client.post(path, {"run_ids": invalid})[0] == 400
        assert {r["run_id"] for r in client.get("/api/results/trash")[1]["results"]} == {
            first,
            second,
        }
    status, result = client.post(path, {"run_ids": [second, second, second]})
    assert status == 200 and result["restored"] == [second]
    assert result["duplicates"] == [second, second]
    assert client.get("/api/library?kind=grid")[1]["results"] == []
    assert [r["run_id"] for r in client.get("/api/results/trash")[1]["results"]] == [first]
    status, result = client.post(path, {"run_ids": [second, first]})
    assert status == 200 and result["restored"] == [first]
    assert result["already_active"] == [second]
    assert client.get("/api/library?kind=grid")[1]["current_id"] == group["id"]
