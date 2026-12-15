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
    with pytest.raises(ValueError, match="原路径"):
        svc.compare_density(src, src, Event(), lambda _: None)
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


@pytest.mark.parametrize("data_used", ["     ", "ORBIT", "u+U  "])
def test_sp3_time_and_velocity(data_used):
    lines = [
        f"#dV2025  1  1  0  0 18.00000000       2 {data_used} CTS   FIT  GFZ",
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
        text[:40] + b"IGS20 GCRS " + text[51:],
        text.replace(b"18.00000000", b"not-a-time"),
    ]:
        with pytest.raises(ValueError):
            parse_sp3([bad], "L01", Event())
    # Interleaving offset 30 s arcs would fabricate a new 15 s cadence.
    shifted = text.replace(b"18.00000000", b"03.00000000").replace(b"48.00000000", b"33.00000000")
    with pytest.raises(ValueError, match="间隔"):
        parse_sp3([text, shifted], "L01", Event())


@pytest.mark.parametrize("files", [[], [b"#dV\n## 0 0 30.0\n%c L cc GPS"]])
def test_sp3_requires_complete_header(files):
    with pytest.raises(ValueError, match="SP3"):
        parse_sp3(files, "L01", Event())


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
    assert a["k_multiplier"] == 1 and b["k_multiplier"] == fit["scale"]
    from zipfile import ZipFile

    exported = svc.export(b["run_id"], Event())
    with ZipFile(svc.download(b["run_id"], exported["export_id"])) as archive:
        assert "calibration.json" in archive.namelist()
        assert b"reference_distance_m" in archive.read("trajectory.csv").splitlines()[0]
    req = svc.request_snapshot(b["run_id"])
    assert datetime.fromisoformat(req["initial_state"]["epoch"]) == START + timedelta(seconds=1800)
    assert req["spacecraft"]["cd"]["value"] == 2.2
    assert req["spacecraft"]["calibration"]["sha256"] == fit["sha256"]
    assert svc.results(b["run_id"])["columns"]["reference_distance_m"][-1] < 1e-4
    import copy

    tampered = copy.deepcopy(req)
    tampered["spacecraft"]["calibration"]["scale"] = 1.2
    with pytest.raises(ValueError, match="倍率"):
        svc.preflight(tampered)
    duplicate = copy.deepcopy(plan)
    duplicate["request"]["spacecraft"] = req["spacecraft"]
    with pytest.raises(ValueError, match="未标定"):
        svc.validate_science(duplicate, Event(), lambda _: None)
    # A direct assessment (including a copied JSON request) must respect the same cut.
    overlapping = copy.deepcopy(req)
    overlapping["initial_state"]["epoch"] = stamp(1799)
    with pytest.raises(ValueError, match="重叠"):
        svc.preflight(overlapping)
    overlapping["environment"] = upload(svc, "density", density(241))["environment"]
    with pytest.raises(ValueError, match="重叠"):
        svc.validate_science(
            {**plan, "request": overlapping, "experiment": "baseline"}, Event(), lambda _: None
        )
    req["spacecraft"]["cd"]["value"] = 1.9
    with pytest.raises(ValueError, match="卫星参数"):
        svc.preflight(req)


def test_acquisition_guards_and_eop(svc):
    from thermodensity.core.exceptions import SimulationCancelled
    from thermodensity.orbit.schemas import EopConfig

    a = svc.assets
    with pytest.raises(ValueError):
        a.read("../tmp")
    with pytest.raises(ValueError):
        a.read("1" * 64)
    with pytest.raises(ValueError):
        a.put(b"")
    with pytest.raises(ValueError):
        a.chunk(dict(content_base64="", offset=0))
    with pytest.raises(ValueError):
        a.chunk(dict(content_base64="YQ==", offset=1, upload="1" * 64))
    with pytest.raises(ValueError):
        a.chunk(dict(content_base64="YQ==", offset=1, upload="upload-" + "a" * 32))
    with pytest.raises(ValueError):
        a.finish("f" * 64, 5)
    with pytest.raises(ValueError):
        a.finish("upload-" + "a" * 32, 10)
    with pytest.raises(ValueError):
        a.ingest(dict(kind="state", files=[]), Event())
    token = Event()
    token.set()
    with pytest.raises(SimulationCancelled):
        read_table(density(), "density", token)
    with pytest.raises(ValueError):
        read_table(b"time_utc,value\n", "eop", Event())
    with pytest.raises(ValueError):
        read_table(density() + b",,", "density", Event())
    epoch = "time_utc,dut1_s,xp_arcsec,yp_arcsec\n"
    vals = (epoch + "".join(f"{stamp(i * 86400)},0.2,0,0\n" for i in [-1, 0, 1])).encode()
    info = upload(svc, "eop", vals)
    EopConfig.model_validate(info["eop"]).provider().check_stencil(
        START, START + timedelta(seconds=30)
    )
    assert a.put(vals) == a.put(vals)
    assert a.fits() == []
    (a.root / "fit-corrupt.json").write_text("broken")
    assert a.fits() == []
    with pytest.raises(ValueError):
        upload(svc, "gravity", vals)


def test_regular_series_coverage_and_schema(svc, orbit_request):
    import numpy as np

    from thermodensity.orbit.calibration import basis
    from thermodensity.orbit.schemas import EnvironmentConfig, OrbitSeries

    info = upload(svc, "density", density(3).replace(b"4e-12", b"8e-12", 1))
    env = info["environment"]
    cfg = EnvironmentConfig.model_validate(env)
    end = START + timedelta(seconds=20)
    air = svc.assets.density(cfg.series, START, end, Event())
    assert air.sample(START + timedelta(seconds=5), 0, 0, 0).density_kg_m3 == pytest.approx(
        6e-12, abs=1e-24
    )
    assert air.step_limit(4) == 6
    with pytest.raises(ValueError):
        air.sample(end + timedelta(seconds=1), 0, 0, 0)
    with pytest.raises(ValueError):
        svc.assets.density(cfg.series, START, orbit_request.end, Event())
    with pytest.raises(ValueError):
        svc.assets.reference(cfg.series, Event())
    with pytest.raises(ValueError):
        EnvironmentConfig.model_validate(dict(env, kind="constant"))
    with pytest.raises(ValueError):
        EnvironmentConfig.model_validate(dict(env, sample_reference=cfg.series))
    for args in [dict(kind="sp3", frame="GCRS"), dict(files=["a" * 64, "b" * 64])]:
        with pytest.raises(ValueError):
            OrbitSeries.model_validate({**env["series"], **args})
    with pytest.raises(ValueError):
        basis(np.ones(6))
    bad = "time_utc,x_m,y_m,z_m,vx_m_s,vy_m_s,vz_m_s\n"
    bad += "".join(f"{stamp(i)},6778,0,0,0,7,0\n" for i in [0, 60])
    with pytest.raises(ValueError, match="m/s"):
        read_table(bad.encode(), "state", Event())


def test_sp3_overlap_and_reference(svc):
    import gzip

    import numpy as np

    from thermodensity.orbit.frames import EarthOrientation
    from thermodensity.orbit.reference_orbit import ReferenceOrbit
    from thermodensity.orbit.schemas import OrbitSeries

    lines = [
        "#cV2025  1  1  0  0  0.00000000       8       IGS20 FIT TEST",
        "## 0 0 10.0",
        "%c L cc UTC",
    ]
    for i in range(8):
        lines.append(f"*  2025  1  1  0 {i // 6} {i % 6 * 10}.00000000")
        lines.append("PL01" + "".join(f"{x:14.6f}" for x in [6800, 76 * i, 0]))
        lines.append("VL01" + "".join(f"{x:14.6f}" for x in [0, 76000, 0]))
    data = "\n".join(lines + ["EOF"]).encode()
    t, v = parse_sp3([gzip.compress(data), data], "L01", Event())
    assert len(t) == 8
    result = upload(svc, "sp3", gzip.compress(data))
    series = OrbitSeries.model_validate(result["reference"])
    with pytest.raises(ValueError):
        ReferenceOrbit(series, (t[:2], v[:2]))
    ref = ReferenceOrbit(series, (t, v))
    eop = EarthOrientation("simplified_zero", "test")
    with pytest.raises(ValueError, match="样本不足"):
        ref.through(START)
    with pytest.raises(ValueError, match="八个节点"):
        ref.through(START + timedelta(seconds=69))
    # An offset cut excludes future native nodes before constructing the spline.
    extra = ReferenceOrbit(
        series, ([*t, t[-1] + timedelta(seconds=10)], np.vstack((v, v[-1] + 1000)))
    )
    cropped = extra.through(START + timedelta(seconds=77))
    assert cropped.end == t[-1]
    sample = START + timedelta(seconds=65)
    assert np.array_equal(cropped.at(sample), ref.at(sample))
    assert not np.array_equal(extra.at(sample), ref.at(sample))
    p = ref.fixed(START + timedelta(seconds=5), eop)
    assert p[1] == pytest.approx(38000)
    assert np.linalg.norm(ref.inertial(START, eop)[:3]) == pytest.approx(6800000)
    with pytest.raises(ValueError):
        ref.at(START - timedelta(seconds=1))
    for bad in [
        b"empty",
        data.replace(b"PL01", b"PL01x\nPL01"),
        data.replace(b"PL01", b"PL01" + b" " * 74 + b"M\nPL01"),
        data.replace(b"0.00000000", b"0.00000001"),
        data.replace(b"UTC", b"GPS").replace(b"2025", b"1970"),
    ]:
        with pytest.raises(ValueError):
            parse_sp3([bad], "L01", Event())


def test_science_failures(svc, orbit_request):
    from copy import deepcopy

    from thermodensity.core.exceptions import SimulationCancelled

    plan = scenario(svc, orbit_request)

    def execute(**kwargs):
        return svc.validate_science({**plan, **kwargs}, Event(), lambda _: None)

    stop = Event()
    stop.set()
    with pytest.raises(SimulationCancelled):
        svc.validate_science(plan, stop, lambda _: None)
    for invalid in [
        dict(fit_hours=1),
        dict(fit_step_s=61),
        dict(experiment="gravity"),
        dict(experiment="baseline"),
    ]:
        with pytest.raises(ValueError):
            execute(**invalid)
    for field, value, match in [
        ("cd", 0, "零"),
        ("rho", 0, "敏感"),
        ("rho", 1e-12, "边界"),
        ("drag", False, "阻力"),
    ]:
        req = deepcopy(plan["request"])
        if field == "cd":
            req["spacecraft"]["cd"]["value"] = value
        elif field == "rho":
            req["environment"]["density_kg_m3"] = value
        else:
            req["forces"]["drag"] = value
        with pytest.raises(ValueError, match=match):
            execute(request=req)
    out = execute(holdout=False)
    assert out["runs"] == []
    assert svc.options()["calibrations"][0]["sha256"] == out["fit"]["sha256"]
    series = upload(svc, "density", density(241))["environment"]
    plan["request"]["environment"] = series
    for args in [dict(experiment="density"), dict(experiment="baseline", daily=True)]:
        with pytest.raises(ValueError):
            execute(**args)
    plan["request"]["environment"]["series"]["satellite"] = "OTHER"
    with pytest.raises(ValueError, match="卫星编号"):
        execute(experiment="baseline")


def test_gravity_variants_and_frozen_domain(svc, orbit_request, monkeypatch):
    import numpy as np

    from thermodensity.orbit.atmosphere import ConstantEnvironment
    from thermodensity.orbit.constants import EARTH_RADIUS_M, MU
    from thermodensity.orbit.gravity_field import Harmonics
    from thermodensity.orbit.observed_density import ReferenceAtmosphere
    from thermodensity.orbit.schemas import OrbitSeries

    plan = scenario(svc, orbit_request)
    plan.update(experiment="gravity", compare_degrees=[60, 90])
    req = plan["request"]
    req["forces"].update(egm96={"degree": 60, "sha256": "a" * 64})
    req["end"] = stamp(120)

    def mock_field(forces):
        if forces.egm96 is None:
            return None
        c = np.zeros((forces.egm96.degree + 1,) * 2)
        c[0, 0] = 1
        return Harmonics(c, np.zeros_like(c), MU, EARTH_RADIUS_M)

    monkeypatch.setattr(svc.assets, "field", mock_field)
    assert svc.preflight(req)["gravity_estimate_s"] > 0
    result = svc.validate_science(plan, Event(), lambda _: None)
    assert len(result["runs"]) == 3
    assert result["runs"][1]["end_m"] == pytest.approx(result["runs"][2]["end_m"], abs=1e-6)
    assert (
        svc.store.manifest(result["runs"][1]["run_id"])["constants"]["gravity_field"]["degree"]
        == 60
    )
    ref = svc.assets.reference(OrbitSeries.model_validate(plan["reference"]), Event())
    eop = orbit_request.eop.provider()
    env = ReferenceAtmosphere(ConstantEnvironment(1e-12, "synthetic"), ref, eop)
    assert env.sample(START, 0, 0, 0).density_kg_m3 == 1e-12
    assert not env.breakpoints(START, START)
    env.altitude_range_m = (0, 1000)
    with pytest.raises(ValueError, match="参考轨道超出"):
        env.sample(START, 0, 0, 0)
    req["environment"] = upload(svc, "density", density())["environment"]
    plan["experiment"] = "baseline"
    req["forces"]["egm96"] = None
    compared = svc.validate_science(plan, Event(), lambda _: None)
    assert compared["density"]["purpose"] == "synthetic"
    assert not compared["runs"][1]["forces"]["drag"]
    assert len(compared["runs"]) == 2
    no_drag = compared["runs"][1]["run_id"]
    assert svc.store.manifest(no_drag)["model_name"] == "未计算密度"
    candidate = result["runs"][0]["run_id"]
    with pytest.raises(ValueError, match="未计算密度"):
        svc.compare_density(candidate, no_drag, Event(), lambda _: None)
    with pytest.raises(ValueError, match="原路径"):
        svc.compare_density(candidate, compared["runs"][0]["run_id"], Event(), lambda _: None)


def test_holdout_is_not_fitted(svc, orbit_request):
    plan = scenario(svc, orbit_request)
    plan.update(holdout=False)
    runs = []
    for delta in (0, 2000):
        series = plan["reference"]
        data = svc.assets.read(series["files"][0]).decode().splitlines()
        for i in range(32, len(data)):
            row = data[i].split(",")
            row[1] = str(float(row[1]) + delta)
            data[i] = ",".join(row)
        series["files"] = [svc.assets.put("\n".join(data).encode())]
        runs.append(svc.validate_science(plan, Event(), lambda _: None)["fit"])
    assert runs[0]["scale"] == runs[1]["scale"]
    assert runs[0]["sha256"] != runs[1]["sha256"]


def test_batch_checks_each_input_again_between_jobs(svc, monkeypatch):
    from thermodensity.orbit.schemas import Forces
    from thermodensity.services import orbit_assets

    assets = svc.assets
    calls = []

    def parse(data, degree):
        calls.append(degree)
        return object()

    assert assets.available_gravity() is None
    monkeypatch.setattr(orbit_assets, "egm96", parse)
    info = upload(svc, "gravity", b"synthetic coefficients")
    key = info["sha256"]
    monkeypatch.setattr(orbit_assets, "EGM96_SHA256", key)
    assert assets.available_gravity() == key
    forces = Forces.model_validate(dict(egm96=dict(sha256=key, degree=20), j2=False))
    with assets.batch():
        assert assets.field(forces) is assets.field(forces)
        assert calls == [90, 20]
    with assets.batch():
        assets.field(forces)
    assert calls == [90, 20, 20]
    (assets.root / key).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="SHA-256"):
        assets.field(forces)


def test_matrix_design(svc, orbit_request):
    from thermodensity.orbit.schemas import Calibration
    from thermodensity.services.orbit_validation_service import ValidationPlan, variants

    plan = scenario(svc, orbit_request)
    plan.update(experiment="matrix", path="reference", models=["nrlmsis21", "nrlmsis21"])
    req = plan["request"]
    req["forces"]["egm96"] = dict(sha256="a" * 64, degree=60)
    req["environment"] = upload(svc, "density", density(241))["environment"]
    with pytest.raises(ValueError, match="观测"):
        variants(svc, ValidationPlan.model_validate(plan), None)
    # Contract only. No observational data are fetched, written or propagated.
    req["environment"].update(
        scenario="historical",
        series=dict(
            kind="density",
            files=["b" * 64],
            purpose="observation",
            source="schema only",
            satellite="L01",
        ),
    )
    link = Calibration(sha256="c" * 64, scale=1.2)
    pairs = variants(svc, ValidationPlan.model_validate(plan), link)
    a, b, c, d, g = [r for _, r in pairs]
    assert a.forces.j2 and b.forces.egm96 and not b.forces.j2
    assert not a.spacecraft.calibration and not b.spacecraft.calibration
    assert c.spacecraft.calibration == d.spacecraft.calibration == link
    assert d.environment.sample_reference.satellite == "L01"
    assert d.environment.driver_mode == "database"
    assert not g.forces.drag


def test_daily_reset_summary(svc, orbit_request, monkeypatch):
    from types import SimpleNamespace

    from thermodensity.orbit.schemas import OrbitSimulationRequest

    plan = scenario(svc, orbit_request)
    plan.update(experiment="baseline", daily=True)
    # Mock two full days without computing a long trajectory.
    req = plan["request"]
    req["end"] = stamp(2 * 86400)
    req["environment"] = upload(svc, "density", density(2 * 8640 + 1))["environment"]
    initial = OrbitSimulationRequest.model_validate(req).initial_state
    ref = SimpleNamespace(
        coverage=lambda *_: None,
        summary=lambda: {},
        initial=lambda t: initial.model_copy(update={"epoch": t}),
    )
    monkeypatch.setattr(svc.assets, "reference", lambda *_: ref)
    monkeypatch.setattr(svc, "prepare", lambda *_: None)
    starts = []

    def run(payload, *_):
        starts.append(datetime.fromisoformat(payload["initial_state"]["epoch"]))
        stats = {"end_m": len(starts), "curve": [[0], [1], [2]]}
        return {
            "run_id": str(len(starts)),
            "manifest": {"partial": False, "diagnostics": {"assessment": stats}},
        }

    monkeypatch.setattr(svc, "run", run)
    result = svc.validate_science(plan, Event(), lambda _: None)
    assert starts == [START, START, START + timedelta(days=1), START + timedelta(days=1)]
    assert [s["median_end_m"] for s in result["daily_summary"]] == [2, 3]
    assert result["runs"][1]["curve"] == [[0], [2]]
