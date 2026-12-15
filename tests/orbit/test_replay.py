"""Synthetic state and density files only. No external orbit products required."""

import base64
from datetime import UTC, datetime, timedelta
from threading import Event

import pytest

from thermodensity.core.config import AppSettings
from thermodensity.orbit.reference_orbit import parse_sp3, read_table
from thermodensity.services.desktop_workspace import DesktopWorkspace

START = datetime(2025, 1, 1, tzinfo=UTC)


def stamp(sec):
    return (START + timedelta(seconds=sec)).isoformat()


@pytest.fixture
def svc(tmp_path):
    with_workspace = DesktopWorkspace.open(AppSettings(data_root=tmp_path / "isolated"))
    yield with_workspace.orbit
    with_workspace.close()


def upload(svc, kind, data, **kw):
    offset = 0
    parts = []
    token = None
    for chunk in [data[:12], data[12:]]:
        if not chunk:
            continue
        info = svc.assets.chunk(
            dict(content_base64=base64.b64encode(chunk), offset=offset, upload=token)
        )
        token, offset = info["upload"], info["size"]
    parts.append(info)
    return svc.import_orbit_data(
        dict(
            kind=kind,
            source="generated offline test",
            satellite="L01",
            purpose="synthetic",
            files=parts,
            **kw,
        ),
        Event(),
    )


def density(n=61):
    return (
        "time_utc,density_kg_m3\n" + "".join(f"{stamp(i * 10)},4e-12\n" for i in range(n))
    ).encode()


def test_samples_and_replay(svc, orbit_request):
    data = upload(svc, "density", density())
    payload = orbit_request.model_dump(mode="json")
    payload.update(
        environment=data["environment"], end=stamp(600), output_step_s=60, forces={"drag": True}
    )
    result = svc.run(payload, Event(), lambda _: None)
    assert result["manifest"]["sample_count"] == 11
    assert result["manifest"]["diagnostics"]["accepted_steps"] >= 60
    assert result["manifest"]["status"] == "completed"
    src = result["run_id"]
    new = svc.run(svc.rerun_payload(src), Event(), lambda _: None, frozen_run_id=src)
    assert new["manifest"]["status"] == "completed"
    assert svc.results(src)["columns"]["density_kg_m3"][3] == 4e-12
    payload["environment"]["scenario"] = "forecast"
    with pytest.raises(ValueError):
        svc.preflight(payload)
    key = data["environment"]["series"]["files"][0]
    (svc.assets.root / key).write_bytes(b"altered fixture")
    with pytest.raises(ValueError, match="SHA-256"):
        svc.run(svc.rerun_payload(src), Event(), lambda _: None, frozen_run_id=src)


@pytest.mark.parametrize("bad", [b"0", b"nan", b"-1", b""])
def test_invalid_density(bad):
    with pytest.raises(ValueError):
        read_table(density(2).replace(b"4e-12", bad), "density", Event())


def test_gap(svc):
    with pytest.raises(ValueError, match="间隔"):
        upload(svc, "density", density(4).replace(stamp(30).encode(), stamp(40).encode()))


def test_sp3_time_and_velocity():
    lines = [
        "#dV2025  1  1  0  0 18.00000000       2       CTS   FIT  GFZ",
        "## 0 0 30.0",
        "%c L cc GPS",
    ]
    for sec in [18, 48]:
        lines.append(f"*  2025  1  1  0  0 {sec}.00000000")
        for k, v in [("P", [6800.0, 0.0, 0.0]), ("V", [0.0, 76000.0, 0.0])]:
            lines.append(k + "L01" + "".join(f"{x:14.6f}" for x in v))
    text = "\n".join(lines + ["EOF"]).encode()
    times, values = parse_sp3([text], "L01", Event())
    assert times == [START, START + timedelta(seconds=30)]
    assert values[0].tolist() == [6800000, 0, 0, 0, 7600, 0]
    for bad in [
        text.replace(b"GPS", b"TAI"),
        text.replace(b"VL01", b"VL02"),
        text.replace(b"CTS", b"XXX"),
    ]:
        with pytest.raises(ValueError):
            parse_sp3([bad], "L01", Event())


def scenario(svc, orbit_request):
    from thermodensity.orbit.atmosphere import ConstantEnvironment
    from thermodensity.orbit.propagation import OrbitPropagator
    from thermodensity.orbit.schemas import OrbitSimulationRequest

    payload = orbit_request.model_dump(mode="json")
    payload.update(end=stamp(2400), output_step_s=60, forces={"drag": True, "j2": False})
    payload["environment"]["density_kg_m3"] = 1e-11
    req = OrbitSimulationRequest.model_validate(payload)
    points = []
    OrbitPropagator().propagate(
        req, ConstantEnvironment(1.5e-11, "synthetic"), Event(), lambda _: None, points.extend
    )
    states = "time_utc,x_m,y_m,z_m,vx_m_s,vy_m_s,vz_m_s\n"
    for p in points:
        states += (
            p["time_utc"]
            + ","
            + ",".join(map(str, [*p["position_gcrs_m"], *p["velocity_gcrs_m_s"]]))
            + "\n"
        )
    ref = upload(svc, "state", states.encode(), frame="GCRS")
    return dict(
        request=payload,
        reference=ref["reference"],
        fit_hours=0.5,
        fit_step_s=60,
        experiment="calibration",
    )


def test_fit_and_holdout(svc, orbit_request):
    plan = scenario(svc, orbit_request)
    result = svc.validate_science(plan, Event(), lambda _: None)
    fit = result["fit"]
    assert fit["scale"] == pytest.approx(1.5, abs=1e-5)
    assert fit["rmse_after_m"] < 1e-4
    assert len(result["runs"]) == 2
    a, b = result["runs"]
    assert b["end_m"] < 1e-4 and a["end_m"] > 0.05
    req = svc.request_snapshot(b["run_id"])
    assert datetime.fromisoformat(req["initial_state"]["epoch"]) == START + timedelta(seconds=1800)
    assert req["spacecraft"]["cd"]["value"] == 2.2
    assert req["spacecraft"]["calibration"]["sha256"] == fit["sha256"]
    assert svc.results(b["run_id"])["columns"]["reference_distance_m"][-1] < 1e-4
    req["spacecraft"]["cd"]["value"] = 1.9
    with pytest.raises(ValueError, match="卫星参数"):
        svc.preflight(req)
