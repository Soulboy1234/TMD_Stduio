"""Synthetic complete minute/day inputs; no network or real model weights."""

from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from thermodensity.core.exceptions import DriverError
from thermodensity.core.schemas import DriverMode, QualityPolicy, SimulationRequest, SourceRecord
from thermodensity.data.types import EPOCH
from thermodensity.models.drivers.database import IndexedValues
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.drivers.tmd_resnet import (
    PARAMETERS,
    TmdResNetDatabaseProvider,
    required_minutes,
)
from thermodensity.models.tmd_resnet import TmdResNet
from thermodensity.models.tmd_resnet.features import encode, history_means

MINUTE = timedelta(minutes=1)


def value(parameter, time):
    minute = (time - EPOCH) // MINUTE
    if parameter == "F10.7":
        return 100 + ((time - EPOCH).days % 81)
    base = {
        "SYM-H": -70,
        "AE": 10,
        "bx_gsm": -8,
        "by_gsm": -9,
        "bz_gsm": -10,
        "proton_density": 5,
        "sw_speed": 330,
        "proton_temperature": 20000,
    }[parameter]
    return base + (minute % 97) * (100 if parameter == "proton_temperature" else 0.1)


class Reader:
    has_updates = False

    def __init__(self, *, invalid=None, quality="valid"):
        self.calls = []
        self.invalid = invalid
        self.quality = quality

    def session(self):
        return nullcontext(self)

    def read(
        self,
        product,
        parameter,
        times,
        unit,
        *,
        synchronize,
        retain_invalid=False,
        allow_missing=False,
    ):
        tags = sorted(set(times))
        self.calls.append((product, parameter, tags, synchronize))
        values = {t: value(parameter, t) for t in tags}
        if self.invalid and parameter == self.invalid[0]:
            values[tags[0]] = self.invalid[1]
        return IndexedValues(
            values,
            (
                SourceRecord(
                    "omni",
                    product.product_id,
                    source_version="synthetic",
                    quality_flags=(self.quality,),
                    source_time_tags=tuple(tags),
                    observation_revision_ids=tuple(range(1, len(tags) + 1)),
                    prediction_status="not_predicted",
                    interpolation_status="filled" if self.quality == "interpolated" else "none",
                ),
            ),
        )


def resolve(reader, times, **kwargs):
    request = SimulationRequest(
        model="tmd_resnet",
        time=times,
        altitude_km=400,
        latitude=0,
        longitude=0,
        driver_mode="database",
        **kwargs,
    )
    meta = TmdResNet().get_metadata()
    return request, DriverResolver(
        {("tmd_resnet", DriverMode.DATABASE): TmdResNetDatabaseProvider(reader)}
    ).resolve(meta, request)


@pytest.mark.parametrize(
    "time", ["2024-02-29T00:00:00Z", "2025-01-01T00:00:30Z", "2025-01-01T00:00:59.999999Z"]
)
def test_complete_database_features_match_manual_and_independent_window_selection(time):
    reader = Reader()
    request, drivers = resolve(reader, time, synchronize=False)
    stamp = request.time_utc.item()
    assert len(reader.calls) == 9
    assert all(not c[3] for c in reader.calls)
    assert all(c[0].cadence_seconds == 60 for c in reader.calls[1:])
    assert reader.calls[0][0].product_id == "omni2_daily"
    assert len(reader.calls[0][2]) == 81
    # Independent selection against fixed UTC inequalities, with no shared window helper.
    for name, upstream in PARAMETERS.items():
        end = stamp - timedelta(minutes=0 if name in {"symh", "ae"} else 8)
        minute_tags = next(c[2] for c in reader.calls if c[1] == upstream)
        expected = [value(upstream, t) for t in minute_tags if end - MINUTE < t <= end]
        answer = [np.mean(expected)]
        for a, b in ((0, 3), (3, 6), (6, 9), (9, 12), (12, 33), (33, 57)):
            tags = [
                t for t in minute_tags if end - timedelta(hours=b) <= t < end - timedelta(hours=a)
            ]
            assert len(tags) == (b - a) * 60
            answer.append(np.mean([value(upstream, t) for t in tags]))
        np.testing.assert_allclose(drivers.values[name], answer, rtol=1e-12, atol=1e-10)
    manual = {
        r.name: ManualValue(drivers.values[r.name], r.unit, r.expected_tags(request))
        for r in TmdResNet().get_metadata().required_drivers
    }
    manual_req = SimulationRequest(
        model="tmd_resnet",
        time=stamp,
        altitude_km=400,
        latitude=0,
        longitude=0,
        driver_mode="manual",
    )
    manual_values = DriverResolver({}).resolve(TmdResNet().get_metadata(), manual_req, manual)
    np.testing.assert_array_equal(encode(request, drivers), encode(manual_req, manual_values))
    assert drivers.provider_id == "duckdb-omni-tmd-resnet"
    assert "shared X axis" in next(p.method for p in drivers.provenance if p.parameter == "bx")
    assert (
        len(
            next(p for p in drivers.provenance if p.parameter == "f107").sources[0].source_time_tags
        )
        == 1
    )
    assert (
        len(
            next(p for p in drivers.provenance if p.parameter == "f107a")
            .sources[0]
            .source_time_tags
        )
        == 81
    )


def test_spatial_broadcast_reuses_unique_utc_reads():
    reader = Reader()
    request = SimulationRequest(
        model="tmd_resnet",
        time="2025-01-01T00:00:00Z",
        altitude_km=400,
        latitude=[[0], [45]],
        longitude=[0, 30, 60],
        driver_mode="database",
    )
    drivers = TmdResNetDatabaseProvider(reader).resolve(request, TmdResNet().get_metadata())
    assert drivers.values["symh"].shape == (2, 3, 7)
    assert len(reader.calls) == 9
    assert len(reader.calls[1][2]) == 3421
    assert drivers.values["symh"][0, 0].tolist() == drivers.values["symh"][1, 2].tolist()


@pytest.mark.parametrize(
    "invalid",
    [
        ("F10.7", 999.9),
        ("F10.7", np.nan),
        ("SYM-H", np.inf),
    ],
)
def test_invalid_raw_samples_not_hidden_by_averaging(invalid):
    with pytest.raises(DriverError, match="invalid"):
        resolve(Reader(invalid=invalid), "2025-01-01T00:00:00Z")


def test_source_quality_preserved_and_rejected_by_policy():
    with pytest.raises(DriverError, match="quality"):
        resolve(Reader(quality="interpolated"), "2025-01-01T00:00:00Z")
    _, drivers = resolve(
        Reader(quality="interpolated"),
        "2025-01-01T00:00:00Z",
        quality_policy=QualityPolicy(allow_interpolated=True),
    )
    assert all("interpolated" in s.quality_flags for p in drivers.provenance for s in p.sources)


def test_minute_gap_and_epsilon_do_not_take_future_sample():
    t = datetime(2025, 1, 1, 0, 0, 59, 999999, tzinfo=UTC)
    tags = required_minutes((t,), delayed=True)
    end = t - timedelta(minutes=8)
    assert max(tags) <= end
    values = {p: value("AE", p) for p in tags}
    del values[min(values)]
    with pytest.raises(ValueError, match="Incomplete"):
        history_means(values, (t,), delayed=True)


@pytest.mark.parametrize("mode", ["minute_linear", "linear"])
def test_density_samples_resolved_physical_drivers_at_native_nodes(mode):
    import json

    midnight = datetime(2025, 1, 1, tzinfo=UTC)
    left = midnight - MINUTE
    targets = [left + MINUTE * 0.25, left + MINUTE * 0.75, midnight]
    reader = Reader()
    _, samples = resolve(reader, [targets, targets], driver_interpolation=mode)
    _, nodes = resolve(Reader(), [left, midnight], driver_interpolation="step")
    assert len(reader.calls) == 9
    assert len(reader.calls[1][2]) == 3422
    assert max(reader.calls[1][2]) == midnight
    assert max(reader.calls[3][2]) == midnight - 8 * MINUTE
    # All eight current values and 48 histories, before nonlinear feature encoding.
    for name in PARAMETERS:
        first, last = nodes.values[name]
        expected = [first + f * (last - first) for f in (0.25, 0.75, 1)]
        np.testing.assert_allclose(samples.values[name], [expected, expected], atol=1e-11)
    for name in ("f107", "f107a"):
        first, last = nodes.values[name]
        fractions = (1 - 45 / 86400, 1 - 15 / 86400, 1) if mode == "linear" else (0, 0, 1)
        expected = [first + f * (last - first) for f in fractions]
        np.testing.assert_allclose(samples.values[name], [expected, expected])
    traces = {p.parameter: p for p in samples.provenance}
    for name, trace in traces.items():
        linear = name in PARAMETERS or mode == "linear"
        if linear:
            sampling = json.loads(trace.method)["time_sampling"]
            assert sampling["cadence_seconds"] == (60 if name in PARAMETERS else 86400)
            first = sampling["brackets"][0]
            assert first["time_utc"] == targets[0].isoformat()
            assert first["right_utc"] == midnight.isoformat()
            assert first["right_weight"] == (0.25 if name in PARAMETERS else 1 - 45 / 86400)
        else:
            assert "time_sampling" not in trace.method
    assert len(json.loads(traces["bx"].method)["valid_counts"]) == 2


def test_density_time_sampling_keeps_original_source_quality_checks():
    with pytest.raises(DriverError, match="source marks as interpolated"):
        resolve(
            Reader(quality="interpolated"), "2025-01-01T00:00:30Z", driver_interpolation="linear"
        )
    _, exact = resolve(Reader(), "2025-01-01T00:00:00Z", driver_interpolation="linear")
    assert len(exact.provenance[0].sources[0].source_time_tags) == 1
    assert len(exact.provenance[1].sources[0].source_time_tags) == 81
    assert len(exact.provenance[2].sources[0].source_time_tags) == 3421
