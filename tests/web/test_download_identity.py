"""Selection, probe and download identity on one isolated synthetic console."""

import csv
import json
from io import BytesIO, StringIO
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
from zipfile import ZipFile

import httpx
import pytest
from conftest import grid_payload, mock_http, wait_job


def completed(client, path, data):
    code, job = client.post(path, data)
    assert code == 202, job
    terminal = wait_job(client, job["id"])
    assert terminal["status"] == "completed", terminal
    return terminal["result"]


def download(client, payload):
    result = completed(client, "/api/results/export", payload)
    with urlopen(client.base + result["download_url"], timeout=10) as response:
        return ZipFile(BytesIO(response.read()))


def utc(hour):
    return f"2025-01-01T{hour:02}:00:00Z"


@pytest.fixture
def browser(console_factory, monkeypatch):
    console = console_factory()

    def synthetic_index(request):
        name = request.url.params["index"]
        return httpx.Response(
            200,
            json={
                "datetime": [utc(i) for i in (0, 3, 6, 9)],
                name: {"Kp": [1, 2, 3, 4], "ap": [7, 8, 9, 10]}[name],
                "status": ["def"] * 4,
            },
        )

    calls = mock_http(monkeypatch, synthetic_index)
    for key in ("Kp", "ap"):
        completed(
            console.client,
            "/api/sync",
            {
                "source": "gfz",
                "product_id": key,
                "mode": "online",
                "start": utc(0),
                "end": utc(12),
            },
        )
    assert len(calls) == 2
    return console


def preview(client, name="Kp", hour=0, *, scoped=True):
    payload = {"parameters": [name], "start": utc(hour), "end": utc(hour + 6)}
    if scoped:
        payload["workspace_id"] = client.get("/api/bootstrap")[1]["workspace_id"]
    result = completed(client, "/api/browse", payload)
    assert result["count"] == 2 and result["axes"][0]["parameter"] == name
    assert result["image"].startswith("data:image/png;base64,")
    return {"workspace_id": payload.get("workspace_id"), "query_id": result.get("query_id")}


def probe(client, ref, name, hour):
    return client.get(
        "/api/browse/probe?" + urlencode({**ref, "parameter": name, "time": utc(hour)})
    )


@pytest.mark.parametrize(("other", "start"), [("Kp", 6), ("ap", 0)])
def test_chart_probe_csv_and_zip_all_follow_the_same_query(browser, other, start):
    client = browser.client
    first = preview(client)
    second = preview(client, other, start)
    for ref, name, hour, expected in [
        (first, "Kp", 0, [1, 2]),
        (second, other, start, [3, 4] if start else [7, 8]),
    ]:
        status, point = probe(client, ref, name, hour)
        assert status == 200, point
        assert point["time"] == utc(hour)
        assert point["samples"][0]["value"] == expected[0]
        saved = completed(client, "/api/browse/export", ref)
        with download(client, {"source": "browse", **ref}) as package:
            zipped = package.read("observations.csv").decode()
        rows = list(csv.DictReader(StringIO(Path(saved["path"]).read_text())))
        assert rows == list(csv.DictReader(StringIO(zipped)))
        assert [
            (row["parameter"], row["time_utc"][:13].replace(" ", "T"), float(row["value"]))
            for row in rows
        ] == [(name, utc(hour + i * 3)[:13], value) for i, value in enumerate(expected)]
    assert first["query_id"] and first["query_id"] != second["query_id"]


def test_expired_or_partial_preview_token_never_exports_the_latest_table(browser):
    client = browser.client
    first = preview(client)
    for _ in range(4):
        last = preview(client, "Kp", 6)
    previous = client.get("/api/job")[1]["job"]["id"]
    for ref in (
        first,
        {},
        {"query_id": last["query_id"]},
        {"workspace_id": last["workspace_id"]},
        {**last, "query_id": ""},
        {**last, "workspace_id": "other"},
    ):
        assert probe(client, ref, "Kp", 6)[0] == 409
        assert client.post("/api/browse/export", ref)[0] == 409
        assert client.post("/api/results/export", {"source": "browse", **ref})[0] == 409
    assert (
        client.post(
            "/api/browse",
            {
                "workspace_id": "expired",
                "start": utc(0),
                "end": utc(6),
            },
        )[0]
        == 409
    )
    assert client.get("/api/job")[1]["job"]["id"] == previous
    assert not list((browser.state.settings.data_root / "exports").rglob("*.csv"))
    assert not list((browser.state.settings.data_root / "exports").rglob("*.zip"))
    assert probe(client, last, "Kp", 6)[0] == 200


def test_ambiguous_legacy_preview_needs_explicit_selection(browser):
    client = browser.client
    preview(client, scoped=False)
    assert probe(client, {}, "Kp", 0)[0] == 200
    preview(client, "ap", scoped=False)
    assert client.post("/api/browse/export", {})[0] == 409
    assert client.post("/api/results/export", {"source": "browse"})[0] == 409


def test_preview_and_download_expire_when_reopening_the_same_root(browser):
    client = browser.client
    ref = preview(client)
    root = browser.state.settings.data_root
    for target in (root.with_name("other-root"), root):
        assert client.post("/api/workspace", {"data_root": str(target)})[0] == 200
    assert probe(client, ref, "Kp", 0)[0] == 409
    assert client.post("/api/browse/export", ref)[0] == 409
    assert client.post("/api/results/export", {"source": "browse", **ref})[0] == 409
    assert client.get("/api/job")[1]["job"] is None


@pytest.mark.parametrize("output", ["time_series", "latitude_time", "longitude_time"])
def test_time_download_pins_group_kind_and_ordered_runs(console_factory, output):
    console = console_factory()
    client = console.client
    kind = "series" if output == "time_series" else "section"

    def simulate(hour):
        window = {"end": utc(hour + 2), "step_hours": 1}
        if kind == "section":
            window.update(fixed=10, resolution_deg=5)
        result = completed(
            client, "/api/simulation", grid_payload(output=output, time=utc(hour), **{kind: window})
        )
        return {
            "kind": kind,
            "workspace_id": result["workspace_id"],
            "result_ids": [result["result_id"]],
            "run_ids": [field["run_id"] for field in result["fields"]],
        }

    a = simulate(0)
    with download(client, {"kind": kind}) as legacy:
        assert json.loads(legacy.read("result-1.json"))["run_id"] == a["run_ids"][0]
    b = simulate(6)
    pair = {
        **a,
        "result_ids": a["result_ids"] + b["result_ids"],
        "run_ids": a["run_ids"] + b["run_ids"],
        "pair": [f"{ref['result_ids'][0]}:first" for ref in (a, b)],
    }
    with download(client, pair) as comparison:
        saved = json.loads(comparison.read("derived-and-drivers.json"))["comparison"]
        assert [saved["a_run_id"], saved["b_run_id"]] == [a["run_ids"][0], b["run_ids"][0]]
    with download(client, a) as package:
        for i, run in enumerate(a["run_ids"], 1):
            saved = json.loads(package.read(f"result-{i}.json"))
            rows = list(csv.DictReader(StringIO(package.read(f"result-{i}.csv").decode())))
            assert saved["run_id"] == saved["record"]["run_id"] == run
            assert saved["shape"][0] == 3
            assert sorted({row["time_utc"][:13] for row in rows}) == [utc(h)[:13] for h in range(3)]
    for invalid in (
        {"kind": kind},
        {**a, "workspace_id": "other"},
        {**a, "result_ids": b["result_ids"]},
        {**a, "run_ids": a["run_ids"][::-1]},
        {**a, "result_ids": []},
        {**a, "kind": "section" if kind == "series" else "series"},
        {k: v for k, v in a.items() if k != "run_ids"},
    ):
        status, body = client.post("/api/results/export", invalid)
        assert status in (400, 409), body
    assert client.post("/api/results/delete", {"result_ids": a["result_ids"]})[0] == 200
    assert client.post("/api/results/export", a)[0] in (400, 409)
