"""Exercise adapter boundaries using synthetic driver rows and substitute kernels only."""

import os
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import numpy as np
import pytest

from thermodensity.core.exceptions import DriverError, ModelError
from thermodensity.core.schemas import DriverMode, SimulationRequest
from thermodensity.models import jb2008, nrlmsis21
from thermodensity.models.drivers import nrlmsis_automatic as native
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.unavailable import UnavailableModel

T = datetime(2025, 1, 1, 12, tzinfo=UTC)
DAY = timedelta(days=1)


def point(model="nrlmsis21", **changes):
    return SimulationRequest(
        **(dict(model=model, time=T, altitude_km=400, latitude=0, longitude=0) | changes)
    )


def manual(req, meta):
    return {
        r.name: ManualValue(5 if r.name in ("Ap", "dTc") else 120, r.unit, r.time_tags(T)[0])
        for r in meta.required_drivers
    }


@pytest.mark.parametrize("prior", [None, "custom"])
def test_kernel_import_leaves_iers_setting_untouched(monkeypatch, prior):
    if prior is None:
        monkeypatch.delenv("ENABLE_IERS_LOAD", raising=False)
    else:
        monkeypatch.setenv("ENABLE_IERS_LOAD", prior)

    class KernelModule:
        @property
        def JB2008(self):
            assert os.environ.get("ENABLE_IERS_LOAD") == prior
            return sentinel

    sentinel = Mock()
    monkeypatch.setitem(
        sys.modules, "thermodensity.models._pyatmos127.jb2008.JB2008_subfunc", KernelModule()
    )
    jb2008._load_kernel.cache_clear()
    try:
        assert jb2008._load_kernel() is sentinel
        assert os.environ.get("ENABLE_IERS_LOAD") == prior
    finally:
        jb2008._load_kernel.cache_clear()


def test_jb_geometry_range_and_units(monkeypatch):
    adapter = jb2008.Jb2008()
    meta = adapter.get_metadata()
    req = point("jb2008", driver_mode="manual")
    drivers = DriverResolver({}).resolve(meta, req, manual(req, meta))
    assert adapter.validate_inputs(req, drivers).allowed
    for change in (
        dict(altitude_km=89),
        dict(time=T.replace(year=2051)),
        dict(time=T.replace(year=1949)),
    ):
        assert not adapter.validate_inputs(point("jb2008", **change), drivers).allowed
    bad = point("jb2008", model_options={"latitude_convention": "unknown"})
    assert not adapter.validate_inputs(bad, drivers).allowed
    with pytest.raises(ModelError, match="latitude_convention"):
        adapter.calculate(bad, drivers)
    monkeypatch.setattr(jb2008, "_load_kernel", lambda: lambda *args: ((800, 700), 1.0))
    with pytest.raises(ModelError, match="sanity"):
        adapter.calculate(req, drivers)


def test_msis_daily_and_history_are_distinct(monkeypatch):
    adapter = nrlmsis21.Nrlmsis21()
    req = point(driver_mode="manual", model_options={"geomagnetic_activity": "daily"})
    meta = adapter.get_metadata()
    supplied = manual(req, meta)
    drivers = DriverResolver({}).resolve(meta, req, supplied)
    assert adapter.validate_inputs(req, drivers).allowed
    storm = point(driver_mode="manual", model_options={"geomagnetic_activity": "storm"})
    history = replace(drivers, values={**drivers.values, "ap_history": np.arange(6)})
    assert not adapter.validate_inputs(storm, drivers).allowed
    assert not adapter.validate_inputs(req, history).allowed
    assert not adapter.validate_inputs(point(altitude_km=1e6), drivers).allowed
    mock = Mock(return_value=np.zeros((1, 2)))
    monkeypatch.setattr(nrlmsis21.pymsis, "calculate", mock)
    with pytest.raises(ModelError, match="shape"):
        adapter.calculate(req, drivers)
    np.testing.assert_array_equal(mock.call_args.kwargs["aps"], [[5] * 7])
    mock.return_value = np.zeros((1, len(nrlmsis21.pymsis.Variable)))
    with pytest.raises(ModelError, match="sanity"):
        adapter.calculate(storm, history)
    np.testing.assert_array_equal(mock.call_args.kwargs["aps"], [[5, 0, 1, 2, 3, 4, 5]])
    assert mock.call_args.kwargs["geomagnetic_activity"] == -1


def test_resolver_checks_all_sources_and_shapes():
    meta = nrlmsis21.Nrlmsis21().get_metadata()
    resolver = DriverResolver({})
    req = point(driver_mode="manual")
    inputs = manual(req, meta)
    for field, bad, reason in [("values", [1, 2], "broadcast"), ("time_tags", [T, T], "shape")]:
        changed = replace(inputs["Ap"], **{field: bad})
        with pytest.raises(DriverError, match=reason):
            resolver.resolve(meta, req, inputs | {"Ap": changed})
    with pytest.raises(DriverError, match="manual mode"):
        resolver.resolve(meta, point(), inputs)
    with pytest.raises(DriverError, match="provider configured"):
        resolver.resolve(meta, point())
    good = resolver.resolve(meta, req, inputs)
    trace, *others = good.provenance
    for bad, reason in [
        (replace(good, mode=DriverMode.DATABASE), "different driver mode"),
        (replace(good, values={}), "missing"),
        (replace(good, provenance=(trace, *good.provenance)), "provenance"),
        (replace(good, provenance=(replace(trace, sources=()), *others)), "sources"),
        (replace(good, provenance=(replace(trace, unit="nT"), *others)), "units"),
        (replace(good, provenance=(replace(trace, time_tags=np.array([T])), *others)), "tags"),
    ]:
        with pytest.raises(DriverError, match=reason):
            resolver._validate(req, meta, bad)
    unavailable = UnavailableModel(replace(meta, validation_status="pending"))
    assert not unavailable.validate_inputs(req, good).allowed
    with pytest.raises(ModelError, match="pending"):
        unavailable.calculate(req, good)


def test_daily_cache_identity_duplicates_and_provisional_rows(tmp_path, monkeypatch):
    path = tmp_path / "synthetic.csv"
    path.write_text("DATE,F10.7_DATA_TYPE\n2025-01-01,PRM\n2025-01-01,OBS\n2025-01-01,OBS\n")
    identity = native._identity(path)
    with pytest.raises(DriverError, match="Duplicate UTC"):
        native._read_cache(path, identity)
    with pytest.raises(DriverError, match="changed"):
        native._read_cache(path, (0, 0, 0))
    monkeypatch.setattr(native, "_identity", Mock(side_effect=[identity, (0, 0, 0)]))
    with pytest.raises(DriverError, match="changed"):
        native._read_cache(path, identity)


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("absent", "no observed flux"),
        ("history", "ap history"),
        ("daily", "exact UTC"),
        ("warning", "inconsistent"),
        ("missing_day", "Invalid native daily"),
        ("successor", "successor"),
        ("linear", "linear drivers"),
        ("linear_ap", "linear ap history"),
        ("substitution", "substitution disagrees"),
    ],
)
def test_native_cache_corroboration_refuses_invalid_evidence(tmp_path, fault, reason):
    day = T.replace(hour=0)
    rows = {
        day + i * DAY: {
            "F10.7_OBS": "120",
            "F10.7_OBS_CENTER81": "125",
            "F10.7_DATA_TYPE": "OBS",
            "AP_AVG": "5",
            **{f"AP{k}": "4" for k in range(1, 9)},
        }
        for i in range(-4, 2)
    }
    ap = np.array([[5.0, 4, 4, 4, 4, 4, 4]])
    mean = np.array([125.0])
    blended = (np.array([120.0]), mean.copy(), ap.copy())
    if fault == "absent":
        rows[day - DAY]["F10.7_OBS"] = "0"
    if fault == "history":
        rows[day]["AP5"] = "-1"
    if fault == "daily":
        ap[0, 0] = 55
    if fault == "successor":
        rows[day + DAY]["AP_AVG"] = "401"
    if fault == "linear":
        blended[0][0] = 123
    if fault == "linear_ap":
        blended[2][0, 1] = 3.99
    if fault == "missing_day":
        rows[day]["F10.7_OBS_CENTER81"] = "0"
        mean[0] = 0
    if fault == "substitution":
        rows[day - DAY]["F10.7_OBS"] = "450"
    req = point(
        driver_interpolation="linear", model_options={"geomagnetic_activity": "storm_interp"}
    )
    with pytest.raises(DriverError, match=reason):
        native.NrlmsisAutomaticProvider._corroborate(
            req,
            nrlmsis21.Nrlmsis21().get_metadata(),
            [T],
            np.array([120.0]),
            mean,
            ap,
            blended,
            rows,
            tmp_path / "synthetic.csv",
            "a" * 64,
            url=None,
            native_flagged=fault == "warning",
        )


def test_database_rejects_out_of_domain_flux_and_storm_correction():
    from thermodensity.core.schemas import ProvenanceStatus
    from thermodensity.models.drivers import jb2008 as storm
    from thermodensity.models.drivers.database import IndexedValues
    from thermodensity.models.drivers.nrlmsis_database import NrlmsisDatabaseProvider

    reader = Mock()
    reader.read.return_value = IndexedValues({T: 401.0}, ())
    with pytest.raises(DriverError, match="GFZ Fobs outside"):
        NrlmsisDatabaseProvider(reader).resolve(point(), nrlmsis21.Nrlmsis21().get_metadata())
    reader.read.assert_called_once()
    indices = {
        r.name: IndexedValues(dict.fromkeys(r.time_tags(T), 120.0), ())
        for r in storm.JB_REQUIREMENTS
    }
    indices["dTc"] = IndexedValues({T: 2001.0}, ())
    with pytest.raises(DriverError, match="Invalid SET dTc"):
        storm.assemble(
            point("jb2008"),
            jb2008.Jb2008().get_metadata(),
            "synthetic",
            indices,
            ProvenanceStatus.UNKNOWN,
        )


def test_offline_driver_session_rejects_mismatched_units_and_closes_http(tmp_path, monkeypatch):
    import httpx
    import pandas as pd

    from thermodensity.core.config import AppSettings
    from thermodensity.data.providers.gfz import GfzProvider
    from thermodensity.models.drivers.database import DatabaseDriverReader, gfz_sync

    data = Mock()
    data.repository.database_path = tmp_path / "db" / "fixture.duckdb"
    data.query_dataframe.return_value = pd.DataFrame(
        [{"time_utc": T, "unit": "wrong", "value": 10}]
    )
    reader = DatabaseDriverReader(data, None)
    with reader.session() as session:
        assert session is reader
        with pytest.raises(DriverError, match="missing 1"):
            session.read(GfzProvider().products[0], "Kp", [T], "index", synchronize=False)
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: pytest.fail("unexpected download"))
    )
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client)
    with gfz_sync(AppSettings(data_root=tmp_path), data.repository):
        assert not client.is_closed
    assert client.is_closed
