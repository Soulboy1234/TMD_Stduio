from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from thermodensity.core.exceptions import DriverError
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.schemas import (
    DriverInterpolation,
    DriverMode,
    ProvenanceStatus,
    SimulationRequest,
    SourceRecord,
)
from thermodensity.core.section import SectionTimeSeriesRequest
from thermodensity.core.time_series import PointTimeSeriesRequest
from thermodensity.models.base import DriverRequirement, ModelMetadata, ResolvedDrivers
from thermodensity.models.drivers.database import IndexedValues
from thermodensity.models.drivers.interpolation import (
    BIN,
    bin_fraction,
    blend,
    blend_each,
    day_fraction,
)
from thermodensity.models.drivers.manual import ManualDriverProvider
from thermodensity.models.drivers.nrlmsis_database import (
    NrlmsisDatabaseProvider,
    history_columns,
)
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.jb2008 import Jb2008
from thermodensity.models.nrlmsis21 import Nrlmsis21, ap_bins, use_storm_history


def request(**overrides):
    args = dict(
        model="sample",
        time="2025-01-01T12:00:00Z",
        altitude_km=400,
        latitude=0,
        longitude=120,
        driver_mode="automatic",
    )
    return SimulationRequest(**(args | overrides))


def metadata(*, interpolations=(DriverInterpolation.STEP,)):
    requirement = DriverRequirement("flux", "sfu", "at request time", lambda t: (t,), 10, 500)
    return ModelMetadata(
        "sample",
        "Sample",
        "1.0",
        None,
        "local",
        "local",
        (100, 1000),
        (requirement,),
        frozenset({DriverMode.AUTOMATIC, DriverMode.MANUAL}),
        driver_interpolations=interpolations,
    )


class EchoProvider:
    def resolve(self, request, meta):
        raise AssertionError("An unsupported interpolation must be rejected before the provider")


def test_day_fraction_counts_from_midnight():
    start = datetime(2025, 1, 1, tzinfo=UTC)

    assert day_fraction(start) == 0
    assert day_fraction(start + timedelta(hours=6)) == 0.25
    assert day_fraction(start + timedelta(hours=23, minutes=54)) == pytest.approx(0.99583, abs=1e-5)


def test_bin_fraction_counts_from_the_three_hour_boundary():
    start = datetime(2025, 1, 1, 9, tzinfo=UTC)

    assert bin_fraction(start) == 0
    assert bin_fraction(start + timedelta(hours=1, minutes=30)) == 0.5
    assert bin_fraction(start + timedelta(hours=2, minutes=54)) == pytest.approx(0.96667, abs=1e-5)
    assert bin_fraction(start + BIN) == 0


def test_blend_reaches_both_published_samples():
    assert blend(6.0, 20.0, 0) == 6.0
    assert blend(6.0, 20.0, 1) == 20.0
    assert blend(6.0, 20.0, 0.25) == 9.5


def test_blend_each_keeps_the_history_width():
    assert blend_each((6, 5, 9, 6, 3.75, 3.25), (20, 6, 5, 9, 4.0, 3.5), 0.5) == (
        13.0,
        5.5,
        7.0,
        7.5,
        3.875,
        3.375,
    )
    with pytest.raises(ValueError, match="same width"):
        blend_each((1.0,), (1.0, 2.0), 0.5)


def test_request_defaults_to_step_and_accepts_linear():
    assert request().driver_interpolation is DriverInterpolation.STEP
    assert request(driver_interpolation="linear").driver_interpolation is DriverInterpolation.LINEAR
    with pytest.raises(ValueError):
        request(driver_interpolation="spline")


def test_every_request_kind_carries_the_interpolation():
    grid = GridRequest(
        "sample", "2025-01-01T12:00:00Z", 400, GlobalGrid(5), driver_interpolation="linear"
    )
    series = PointTimeSeriesRequest(
        "sample",
        "2025-01-01T00:00:00Z",
        "2025-01-01T03:00:00Z",
        timedelta(hours=1),
        400,
        0,
        120,
        driver_interpolation="linear",
    )
    section = SectionTimeSeriesRequest(
        "sample",
        "2025-01-01T00:00:00Z",
        "2025-01-01T03:00:00Z",
        timedelta(hours=1),
        400,
        "latitude",
        120,
        5,
        driver_interpolation="linear",
    )

    assert grid.driver_interpolation is DriverInterpolation.LINEAR
    assert grid.point_request().driver_interpolation is DriverInterpolation.LINEAR
    assert series.driver_interpolation is DriverInterpolation.LINEAR
    assert series.sampling_request().driver_interpolation is DriverInterpolation.LINEAR
    assert section.driver_interpolation is DriverInterpolation.LINEAR
    assert section.sampling_request().driver_interpolation is DriverInterpolation.LINEAR


def test_resolver_rejects_a_model_without_the_capability():
    resolver = DriverResolver({("sample", DriverMode.AUTOMATIC): EchoProvider()})

    with pytest.raises(DriverError, match="does not support linear"):
        resolver.resolve(metadata(), request(driver_interpolation="linear"))


def test_only_nrlmsis_declares_linear_support():
    assert DriverInterpolation.LINEAR in Nrlmsis21().get_metadata().driver_interpolations
    assert Jb2008().get_metadata().driver_interpolations == (DriverInterpolation.STEP,)


def test_storm_interp_is_a_storm_option_that_requires_linear():
    metadata_ = Nrlmsis21().get_metadata()
    assert metadata_.model_options["geomagnetic_activity"] == ("daily", "storm", "storm_interp")
    assert use_storm_history(request(model_options={"geomagnetic_activity": "storm_interp"}))
    assert not use_storm_history(request(model_options={"geomagnetic_activity": "daily"}))

    model = Nrlmsis21()
    drivers = ResolvedDrivers(
        values={
            "F10.7": np.float64(150.0),
            "F10.7_81d": np.float64(150.0),
            "Ap": np.float64(4.0),
            "ap_history": np.array([[10.0, 9.0, 8.0, 7.0, 8.0, 7.0]]),
        },
        mode=DriverMode.AUTOMATIC,
        provider_id="fixture",
        provenance=(),
        provenance_status=ProvenanceStatus.PARTIAL,
    )
    aligned = request(
        model_options={"geomagnetic_activity": "storm_interp"},
        driver_interpolation="linear",
    )
    assert model.validate_inputs(aligned, drivers).allowed

    mismatched = request(
        model_options={"geomagnetic_activity": "storm_interp"},
        driver_interpolation="step",
    )
    report = model.validate_inputs(mismatched, drivers)
    assert not report.allowed
    assert "storm_interp requires linear" in report.errors[0]


def test_manual_drivers_cannot_ask_the_model_to_interpolate():
    provider = ManualDriverProvider()

    with pytest.raises(DriverError, match="Manual drivers are already given"):
        provider.resolve(
            request(driver_mode="manual", driver_interpolation="linear"),
            metadata(),
            {},
        )


def _fake_database():
    """Daily and 3 h samples on a regular grid, far enough to cover an 81-day window."""
    start = datetime(2024, 10, 1, tzinfo=UTC)
    flux = {start + timedelta(days=i): 100.0 + i for i in range(200)}
    ap_daily = {start + timedelta(days=i): 5.0 + 0.5 * i for i in range(200)}
    ap_3h = {start + timedelta(hours=3 * i): 2.0 + 0.25 * i for i in range(1600)}
    return flux, ap_daily, ap_3h


class FakeReader:
    def __init__(self, values, *, filled=False):
        self.values = values
        self.filled = filled

    def read(self, product, parameter, times, unit, *, synchronize):
        wanted = set(times)
        missing = wanted - self.values[parameter].keys()
        assert not missing, f"{parameter} missing {sorted(missing)[:3]}"
        return IndexedValues(
            {tag: self.values[parameter][tag] for tag in wanted},
            (
                SourceRecord(
                    "gfz",
                    product.product_id,
                    source_time_tags=tuple(sorted(wanted)),
                    observation_revision_ids=tuple(range(len(wanted))),
                    quality_flags=("interpolated",) if self.filled else ("valid",),
                    interpolation_status="filled" if self.filled else "none",
                ),
            ),
        )


def test_database_provider_blends_daily_and_three_hour_samples():
    flux, ap_daily, ap_3h = _fake_database()
    provider = NrlmsisDatabaseProvider(FakeReader({"F10.7": flux, "Ap": ap_daily, "ap": ap_3h}))
    time = datetime(2024, 12, 31, 13, 30, tzinfo=UTC)
    request_with = request(time=time, driver_mode="database", driver_interpolation="linear")

    drivers = provider.resolve(request_with, Nrlmsis21().get_metadata())

    # 2024-12-31 is 91 days after the first sample, so the request day's flux is
    # 191 sfu while the published driver for that day is the previous day's 190 sfu.
    # 13:30 is 56.25 % through the day and halfway through the 12:00–15:00 bin.
    assert float(drivers.values["F10.7"]) == pytest.approx(190 + 0.5625)
    assert float(drivers.values["Ap"]) == pytest.approx(50.5 + 0.5625 * 0.5)
    bins = ap_bins(time)
    expected = history_columns([0.5 * (ap_3h[tag] + ap_3h[tag + BIN]) for tag in bins])
    assert tuple(drivers.values["ap_history"]) == pytest.approx(expected)
    assert len(drivers.provenance) == 4
    for trace in drivers.provenance:
        assert trace.method.startswith(
            "linear time interpolation between the two bracketing samples;"
        )
        assert trace.sources[0].interpolation_status == "time_linear"
    assert [len(t.sources[0].source_time_tags) for t in drivers.provenance] == [2, 82, 2, 21]
    assert "81 contiguous" in drivers.provenance[1].method


def test_time_interpolation_retains_upstream_gap_filling_for_quality_policy():
    flux, ap_daily, ap_3h = _fake_database()
    reader = FakeReader({"F10.7": flux, "Ap": ap_daily, "ap": ap_3h}, filled=True)
    provider = NrlmsisDatabaseProvider(reader)
    meta = Nrlmsis21().get_metadata()
    r = request(model="nrlmsis21", driver_mode="database", driver_interpolation="linear")
    for trace in provider.resolve(r, meta).provenance:
        source = trace.sources[0]
        assert source.interpolation_status == "time_linear"
        assert "interpolated" in source.quality_conditions()
    resolver = DriverResolver({("nrlmsis21", DriverMode.DATABASE): provider})
    with pytest.raises(DriverError, match="interpolated"):
        resolver.resolve(meta, r)


def test_database_provider_keeps_the_published_samples_by_default():
    flux, ap_daily, ap_3h = _fake_database()
    provider = NrlmsisDatabaseProvider(FakeReader({"F10.7": flux, "Ap": ap_daily, "ap": ap_3h}))
    time = datetime(2024, 12, 31, 13, 30, tzinfo=UTC)

    drivers = provider.resolve(
        request(time=time, driver_mode="database"), Nrlmsis21().get_metadata()
    )

    assert float(drivers.values["F10.7"]) == pytest.approx(190)
    assert float(drivers.values["Ap"]) == pytest.approx(50.5)
    assert all(t.sources[0].interpolation_status == "none" for t in drivers.provenance)
    assert drivers.provenance[0].method is None
    assert drivers.provenance[-1].method == (
        "four 3 h bins then arithmetic means of 12–33 h and 36–57 h"
    )


@pytest.mark.parametrize("activity", ["daily", "storm_interp"])
@pytest.mark.parametrize(
    "hour,minute,tail",
    [
        (0, 0, "absent"),
        (12, 0, "absent"),
        (23, 59, "absent"),
        (21, 0, "bad_ap1"),
        (23, 59, "bad_ap1"),
        (23, 59, "valid"),
    ],
)
def test_automatic_rejects_clipped_file_end_but_keeps_zero_weight_boundary(
    tmp_path, monkeypatch, activity, hour, minute, tail
):
    from thermodensity.models.drivers.nrlmsis_automatic import NrlmsisAutomaticProvider

    # A flat series cannot reveal the package's hold-last-value by numeric checks.
    fields = ["DATE", "F10.7_DATA_TYPE", "F10.7_OBS", "F10.7_OBS_CENTER81", "AP_AVG"]
    fields += [f"AP{i}" for i in range(1, 9)]
    cache = tmp_path / "synthetic.csv"
    day = datetime(2025, 1, 1, tzinfo=UTC)
    rows = [
        f"{(day - timedelta(days=k)).date()},OBS,120,120,5" + ",5" * 8 for k in reversed(range(81))
    ]
    if tail != "absent":
        first_bin = "" if tail == "bad_ap1" else "5"
        rows.append(f"2025-01-02,OBS,120,120,5,{first_bin}" + ",5" * 7)
    cache.write_text("\n".join([",".join(fields), *rows]))
    monkeypatch.setenv("PYMSIS_SPACE_WEATHER_FILE", str(cache))
    monkeypatch.setattr(
        "thermodensity.models.drivers.nrlmsis_automatic.utils.get_f107_ap",
        lambda dates, interpolate: (np.array([120.0]), np.array([120.0]), np.full((1, 7), 5.0)),
    )
    r = request(
        model="nrlmsis21",
        time=day.replace(hour=hour, minute=minute),
        driver_interpolation="linear",
        model_options={"geomagnetic_activity": activity},
    )
    provider = NrlmsisAutomaticProvider()
    metadata_ = Nrlmsis21().get_metadata()
    needs_day = bool(hour or minute)
    needs_bin = activity == "storm_interp" and (hour, minute) == (23, 59)
    if (tail == "absent" and needs_day) or (tail == "bad_ap1" and needs_bin):
        with pytest.raises(DriverError, match="successor"):
            provider.resolve(r, metadata_)
        return
    result = provider.resolve(r, metadata_)
    tags = {p.parameter: p.sources[0].source_time_tags for p in result.provenance}
    tomorrow = day + timedelta(days=1)
    assert tags["Ap"] == ((day, tomorrow) if needs_day else (day,))
    assert max(tags["F10.7_81d"]) == (tomorrow if needs_day else day)
    assert max(tags["F10.7"]) == (day if needs_day else day - timedelta(days=1))
    if activity == "storm_interp":
        assert max(tags["ap_history"]) == (tomorrow if needs_bin else day.replace(hour=hour))
