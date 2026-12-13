"""Persisted synthetic bad minutes are audited/excluded, never written back as fills."""

import json
from datetime import timedelta

import httpx
import numpy as np
import pytest
from test_tmd_resnet_database_service import MINUTE, STAMP, point, seed, service

from thermodensity.core.exceptions import DriverError
from thermodensity.core.schemas import QualityPolicy
from thermodensity.data.ingestion.archive import store_raw
from thermodensity.data.providers.omni import OmniProvider
from thermodensity.data.types import Observation, ProcessingLevel, Quality, TimeWindow
from thermodensity.models.drivers.database import DatabaseDriverReader
from thermodensity.services.data_service import DataService


def add_bad_minute(root, repo, *, stamp=None, value=None, quality=Quality.FILL_VALUE):
    stamp = stamp or STAMP - timedelta(minutes=28)  # 20 minutes before the delayed endpoint
    p = OmniProvider().products[1]
    w = TimeWindow(stamp, stamp + MINUTE)
    raw = store_raw(
        root, p, "data", "https://example.invalid/bad-minute", b"synthetic bad minute", {}, STAMP
    )
    row = Observation(
        stamp,
        "proton_density",
        value,
        "999.99" if value is None else str(value),
        "n/cc",
        "synthetic",
        quality,
        ProcessingLevel.DEFINITIVE,
    )
    job = repo.start_job(p, w, STAMP)
    repo.complete_job(job, p, w, (row,), (raw,), STAMP, 1)
    return stamp


@pytest.mark.parametrize(
    "value,quality,reason",
    [
        (None, Quality.FILL_VALUE, "fill_value"),
        (-1, Quality.VALID, "nonpositive"),
        (999.99, Quality.VALID, "fill_value"),
        (9, Quality.SUSPECT, "suspect"),
    ],
)
def test_filtered_mean_and_audit_survive_service_and_history(tmp_path, value, quality, reason):
    repo = seed(tmp_path)
    tag = add_bad_minute(tmp_path, repo, value=value, quality=quality)
    models = service(tmp_path)
    try:
        field = models.calculate(**point())
        row = models.history.get(field.run_id)
        trace = next(v for v in row["inputs"] if v["parameter"] == "sw_n")
        np.testing.assert_allclose(trace["actual_driver_values"], [7.24] * 7, rtol=1e-12, atol=0)
        stats = json.loads(trace["method"])
        assert stats["cadence_seconds"] == 60 and stats["source_product"] == "OMNI_HRO_1MIN"
        assert stats["valid_counts"] == [[1, 179, 180, 180, 180, 1260, 1440]]
        assert stats["excluded_counts"] == [[0, 1, 0, 0, 0, 0, 0]]
        assert stats["excluded_minutes"] == [{"utc": tag.isoformat(), "reason": reason}]
        assert stats["excluded_source_records"][0]["observation_revision_ids"]
        assert (
            stats["excluded_source_records"][0]["source_url"]
            == "https://example.invalid/bad-minute"
        )
        assert all("fill_value" not in s["quality_flags"] for s in trace["source_records"])
        assert row["calculation_metadata"]["minute_screening"]["sw_n"]["unique_excluded_count"] == 1
        assert any("sw_n" in w and "剔除1" in w for w in row["calculation_metadata"]["warnings"])
        old = repo.query(
            TimeWindow(tag, tag + MINUTE), parameters=("proton_density",), revisions=True
        )
        assert len(old) == 2 and old.iloc[-1].quality_flag == quality.value
        assert field.provenance_status.value == "partial"
    finally:
        models.close()


def test_archived_anomaly_is_not_repeatedly_downloaded(tmp_path, monkeypatch):
    repo = seed(tmp_path)
    add_bad_minute(tmp_path, repo)
    real_client = httpx.Client
    calls = []

    def no_network(request):
        calls.append(request)
        pytest.fail("archived invalid sample caused a new network request")

    monkeypatch.setattr(
        "thermodensity.models.drivers.tmd_resnet.httpx.Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(no_network), **kwargs),
    )
    models = service(tmp_path)
    try:
        field = models.calculate(**(point() | {"synchronize": True}))
        assert field.density_kg_m3 > 0 and calls == []
    finally:
        models.close()


def test_error_option_and_legacy_strict_reader_still_fail(tmp_path):
    repo = seed(tmp_path)
    tag = add_bad_minute(tmp_path, repo, stamp=STAMP - 8 * MINUTE)
    product = OmniProvider().products[1]
    reader = DatabaseDriverReader(DataService(repo), None)
    with pytest.raises(DriverError, match="missing"):
        reader.read(product, "proton_density", [tag], "cm-3", synchronize=False)
    models = service(tmp_path)
    try:
        with pytest.raises(DriverError, match="current minute.*no valid"):
            models.calculate(**point(model_options={"current_gap": "error"}))
    finally:
        models.close()


@pytest.mark.parametrize("absent", [False, True])
@pytest.mark.parametrize("online", [False, True])
def test_current_gap_uses_local_bracket_and_preserves_audit(tmp_path, monkeypatch, absent, online):
    end = STAMP - 8 * MINUTE
    repo = seed(tmp_path, missing=("proton_density", end) if absent else None)
    if not absent:
        add_bad_minute(tmp_path, repo, stamp=end)
    add_bad_minute(tmp_path, repo, stamp=end - MINUTE)
    add_bad_minute(tmp_path, repo, stamp=end - 2 * MINUTE, value=4, quality=Quality.VALID)
    add_bad_minute(tmp_path, repo, stamp=end + MINUTE, value=10, quality=Quality.VALID)
    real_client = httpx.Client
    calls = []

    def no_network(request):
        calls.append(request)
        if absent and online:
            # An absent current label is first offered to normal synchronization.
            # A failed fetch still permits filling from valid local endpoints.
            return httpx.Response(400, text="synthetic unavailable current minute")
        pytest.fail("local bracket should not trigger an upstream request")

    monkeypatch.setattr(
        "thermodensity.models.drivers.tmd_resnet.httpx.Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(no_network), **kwargs),
    )
    models = service(tmp_path)
    try:
        field = models.calculate(**(point() | {"synchronize": online}))
        row = models.history.get(field.run_id)
        trace = next(v for v in row["inputs"] if v["parameter"] == "sw_n")
        values = trace["actual_driver_values"]
        assert values[0] == pytest.approx(8)
        assert values[1] == pytest.approx(7.24 + (4 - 7.24) / 179)
        stats = json.loads(trace["method"])
        fill = stats["current_interpolations"][0]
        assert fill["left_utc"] == (end - 2 * MINUTE).isoformat()
        assert fill["right_utc"] == (end + MINUTE).isoformat()
        assert fill["right_weight"] == pytest.approx(2 / 3)
        assert stats["valid_counts"][0][:2] == [0, 179]
        assert stats["interpolation_endpoint_sources"][0]["observation_revision_ids"]
        assert stats["interpolation_endpoint_sources"][0]["file_hash"]
        derived = next(s for s in trace["source_records"] if s["data_source"] == "studio")
        assert derived["quality_flags"] == ["derived", "interpolated"]
        assert derived["interpolation_status"] == "filled"
        assert derived["source_time_tags"] == [end.isoformat()]
        assert derived["prediction_status"] == "not_predicted"
        assert (
            row["calculation_metadata"]["minute_screening"]["sw_n"]["current_interpolated_count"]
            == 1
        )
        assert any("线性补缺" in w for w in row["calculation_metadata"]["warnings"])
        assert field.provenance_status.value == "partial"
        assert bool(calls) == (absent and online)
        raw = repo.query(TimeWindow(end, end + MINUTE), parameters=("proton_density",))
        assert raw.empty if absent else raw.iloc[0].quality_flag == "fill_value"
    finally:
        models.close()


def test_current_fill_does_not_bypass_source_endpoint_quality_policy(tmp_path):
    repo = seed(tmp_path)
    end = STAMP - 8 * MINUTE
    add_bad_minute(tmp_path, repo, stamp=end)
    add_bad_minute(tmp_path, repo, stamp=end + MINUTE, value=10, quality=Quality.INTERPOLATED)
    models = service(tmp_path)
    try:
        with pytest.raises(DriverError, match="source marks as interpolated"):
            models.calculate(**point())
        field = models.calculate(**point(quality_policy=QualityPolicy(allow_interpolated=True)))
        assert field.density_kg_m3 > 0
    finally:
        models.close()


def test_long_gap_local_endpoints_beyond_request_and_history_audit(tmp_path):
    end = STAMP - 8 * MINUTE
    left, right = end - 20000 * MINUTE, end + 20000 * MINUTE
    repo = seed(tmp_path, missing_parameter="proton_density")
    for stamp, value in [(left, 4), (right, 12), (end + MINUTE, -1)]:
        add_bad_minute(tmp_path, repo, stamp=stamp, value=value, quality=Quality.VALID)
    models = service(tmp_path)
    try:
        field = models.calculate(**point())
        assert field.density_kg_m3 > 0 and field.provenance_status.value == "partial"
        row = models.history.get(field.run_id)
        trace = next(v for v in row["inputs"] if v["parameter"] == "sw_n")
        assert trace["actual_driver_values"][0] == pytest.approx(8)
        stats = json.loads(trace["method"])
        assert stats["history_interpolations"][0]["left_utc"] == left.isoformat()
        assert stats["history_interpolations"][0]["right_utc"] == right.isoformat()
        assert stats["unique_excluded_count"] == 3421
        summary = row["calculation_metadata"]["minute_screening"]["sw_n"]
        assert summary["interpolated_model_times_utc"] == [STAMP.isoformat()]
        assert summary["history_interpolated_count"] == 6
        assert (
            len(
                next(s for s in trace["source_records"] if s["data_source"] == "studio")[
                    "affected_time_windows"
                ]
            )
            == 7
        )
    finally:
        models.close()
