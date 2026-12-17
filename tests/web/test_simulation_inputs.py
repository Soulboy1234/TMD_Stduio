"""Synthetic HTTP contracts for UTC precision, request types and Manual sections."""

from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import Mock

import numpy as np
import pytest
from conftest import TIME, ExampleAdapter, grid_payload, perturbation_source, upload_flux, wait_job

from thermodensity.data.types import parse_utc
from thermodensity.models.base import DriverRequirement
from thermodensity.models.drivers.manual import ManualValue

END = "2025-01-01T13:00:00Z"
OUTPUTS = ("global_grid", "time_series", "latitude_time", "longitude_time")


def request(output):
    return grid_payload(
        output=output,
        models=[dict(model="first", mode="database")],
        series=dict(end=END),
        section=dict(end=END, fixed=30, resolution_deg=2),
    )


@pytest.mark.parametrize(
    "template",
    [
        "2025-01-01T12:00:00.{}Z",
        "2025-01-01 12:00:00.{}Z",
        "20250101T120000.{}Z",
        "2025-01-01T12:00:00.{}+00",
        "2025-01-01T20:00:00,{}+0800",
        "20250101T200000,{}+08:00",
        "2025-01-01t07:00:00.{}-05:00",
    ],
)
def test_utc_precision_before_parsing_all_supported_spellings(template):
    for fraction in ("0000001", "1234560001"):
        with pytest.raises(ValueError, match="microsecond"):
            parse_utc(template.format(fraction))
    expected = datetime(2025, 1, 1, 12, tzinfo=UTC)
    assert parse_utc(template.format("000000000")) == expected
    assert parse_utc(template.format("123456000")) == expected.replace(microsecond=123456)


def no_job(console, monkeypatch):
    start = Mock(side_effect=AssertionError("invalid input registered a job"))
    monkeypatch.setattr(console.state, "_start", start)
    return start


@pytest.mark.parametrize("output", OUTPUTS)
def test_invalid_requests_precede_jobs_providers_and_manual_writes(
    console_factory, monkeypatch, output
):
    console = console_factory()
    start = no_job(console, monkeypatch)
    body = request(output)
    body["models"] = [dict(model="first", mode="manual")]
    body["manual_files"] = [upload_flux(console.client, [TIME, END])]
    malformed = [
        {"time": stamp}
        for stamp in (
            "2025-01-01T12:00:00.0000001Z",
            "2025-01-01 12:00:00.0000001Z",
            "20250101T120000.0000001Z",
            "2025-01-01T12:00:00.0000001+00",
            "2025-01-01T12:00:00,0000001+0000",
            "2025-01-01T12:00:00+00:00:00.0000001",
            "2025-01-01X12:00:00Z",
        )
    ]
    malformed.extend({"output": value} for value in ("time_serie", "", False, None, []))
    malformed.extend({"synchronize": value} for value in ("false", 0, 1, None, []))
    malformed.extend({"quality": value} for value in ("false", 0, [], {"allow_unknowns": True}))
    for key in body["quality"]:
        malformed.extend({"quality": {key: value}} for value in ("false", 0, None))
    malformed.extend({"altitude_km": value} for value in (True, "4_00", "inf", None))
    malformed.extend(
        {"models": [{"model": "first", "options": o}]} for o in ("x", [], {"fake": "x"})
    )
    if output != "global_grid":
        name = "series" if output == "time_series" else "section"
        malformed.extend({name: dict(body[name], step_hours=v)} for v in (True, "inf", 1e300))
        malformed.append({name: dict(body[name], end="2025-01-01 13:00:00.0000001Z")})
    if output != "time_series":
        for value in (True, None, 2.9, "2", 2.0, 3):
            resolution = {"resolution_deg": value}
            malformed.append(
                resolution if output == "global_grid" else {"section": body["section"] | resolution}
            )
    for invalid in malformed:
        payload = body | invalid
        for route in ("/api/simulation", "/api/manual/preview"):
            status, message = console.client.post(route, payload)
            assert status == 400 and message["error"], (invalid, route, status, message)
            assert "CSV" not in message["error"], (invalid, route, message)
    start.assert_not_called()
    assert not console.state.workspace.simulation.models.resolver.modes
    assert not console.state.workspace.history.list_runs()
    assert not (console.state.settings.data_root / "raw" / "manual").exists()


@pytest.mark.parametrize("output", OUTPUTS)
def test_valid_legacy_requests_keep_utc_and_boolean_defaults(console_factory, output):
    adapter = ExampleAdapter("first")
    adapter.metadata = replace(adapter.metadata, database_sync_source="gfz")
    console = console_factory(adapters=[adapter])
    payload = request(output)
    payload["time"] = "20250101T120000.000001000Z"
    if output == "global_grid":
        del payload["output"]
    for key in ("quality", "synchronize", "resolution_deg"):
        del payload[key]
    for key in ("series", "section"):
        payload[key]["end"] = "2025-01-01 13:00:00.000001000+00"
    status, body = console.client.post("/api/simulation", payload)
    assert status == 202, body
    job = wait_job(console.client, body["id"])
    assert job["status"] == "completed", job
    outcome = getattr(
        console.state, {"global_grid": "grid", "time_series": "series"}.get(output, "section")
    )
    req = outcome.fields[0].request
    assert req.time_utc.flat[0].microsecond == 1
    assert req.quality_policy.allow_provisional and not req.quality_policy.allow_predicted
    assert req.synchronize is console.state.preferences.auto_sync


def open_spatial_history(console, payload, data):
    """Seed a spatial record directly. New panel CSVs provide one value per UTC."""
    requests = console.state._section_requests(payload, payload["output"])
    drivers = {name: ManualValue(**values) for name, values in data.items()}
    (field,) = console.state.workspace.section.run(requests, {"first": drivers})
    (req,) = requests
    console.state.workspace.history.save_group(
        "section",
        f"section-{field.run_id}",
        datetime.now(UTC),
        [field],
        dict(axis=req.axis, fixed=req.fixed, resolution_deg=req.resolution_deg),
    )
    status, submitted = console.client.post("/api/history/open", {"run_ids": [field.run_id]})
    assert status == 202, submitted
    job = wait_job(console.client, submitted["id"])
    assert job["status"] == "completed", job


@pytest.mark.parametrize(("output", "count"), [("latitude_time", 91), ("longitude_time", 180)])
def test_manual_section_preserves_spatial_values_through_reopen(console_factory, output, count):
    adapter = ExampleAdapter("first")
    vector = DriverRequirement("vector", "nT", "fixture", lambda stamp: (stamp,), 0, 500, width=2)
    adapter.metadata = replace(adapter.metadata, optional_drivers=(vector,))
    console = console_factory(adapters=[adapter])
    settings = console.state.settings
    stamps = [[TIME], [END]]
    flux = [[80] + [120] * (count - 1), [90] + [130] * (count - 1)]
    vectors = [[[10, 30]] + [[10, 50]] * (count - 1), [[20, 60]] * count]
    data = dict(
        flux=dict(unit="sfu", values=flux, time_tags=stamps),
        vector=dict(unit="nT", values=vectors, time_tags=stamps),
    )
    payload = request(output) | {"models": [dict(model="first", mode="manual")]}
    open_spatial_history(console, payload, data)
    status, panel = console.client.get("/api/perturbation/inputs")
    assert status == 200, panel
    item = panel["models"][0]
    defaults = {x["name"]: x["value"] for x in item["reference"]}
    assert defaults == {"flux": np.median(flux), "vector": np.median(vectors)}
    curves = {x["name"]: x for x in item["curves"]}
    assert curves["flux"]["values"] == [120, 130]
    assert curves["vector"]["component_values"] == [[10, 20], [50, 60]]
    for key, values in (("flux", flux), ("vector", vectors)):
        full = np.array(values).reshape(2, count, -1)
        summary = curves[key]["spatial"]
        assert summary["positions"] == count and summary["statistic"] == "median"
        assert summary["minimum"] == full.min(axis=1).T.tolist()
        assert summary["maximum"] == full.max(axis=1).T.tolist()
    status, body = console.client.post(
        "/api/perturbation",
        {**perturbation_source(console.client, "first"), "model": "first", "reference": defaults},
    )
    assert status == 202, body
    assert wait_job(console.client, body["id"])["status"] == "completed"
    console.stop()

    reopened = console_factory(settings=settings, adapters=[adapter])
    history = reopened.state.workspace.history
    record = history.details(item["run_id"])
    assert {x["parameter"]: x["actual_driver_values"] for x in record["inputs"]} == {
        "flux": flux,
        "vector": vectors,
    }
    query = (
        f"workspace_id={reopened.state.workspace_id}&result_id={panel['result_id']}"
        f"&run_ids={item['run_id']}"
    )
    status, restored = reopened.client.get("/api/perturbation/inputs?" + query)
    assert status == 200, restored
    assert restored["models"][0] == item
    assert restored["result"]["rows"]


def test_uniform_manual_section_and_plateau_with_changing_range(console_factory):
    console = console_factory()
    payload = request("longitude_time")
    stamps = [f"2025-01-01T{hour}:00:00Z" for hour in range(12, 16)]
    payload["section"]["end"] = stamps[-1]
    payload["models"] = [dict(model="first", mode="manual")]
    for variable in (False, True):
        if variable:
            values = [[120] * 180 for _ in stamps]
            values[1][-1] = 175
            data = {"flux": dict(unit="sfu", values=values, time_tags=[[t] for t in stamps])}
            open_spatial_history(console, payload, data)
        else:
            csv = upload_flux(console.client, stamps, 120)
            status, submitted = console.client.post(
                "/api/simulation", dict(payload, manual_files=[csv])
            )
            assert status == 202, submitted
            assert wait_job(console.client, submitted["id"])["status"] == "completed"
        status, panel = console.client.get("/api/perturbation/inputs")
        assert status == 200
        curve = panel["models"][0]["curves"][0]
        if variable:
            assert curve["values"] == [120] * 4
            assert curve["spatial"]["maximum"] == [[120, 175, 120, 120]]
        else:
            assert curve["values"] == [120, 120]
            assert "spatial" not in curve
