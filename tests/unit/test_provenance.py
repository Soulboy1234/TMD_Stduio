"""The console provenance projection: traceable facts, bounded payload."""

import json
import math
from uuid import uuid4

from thermodensity.web.provenance import (
    MAX_SOURCE_RECORDS,
    PROVENANCE_NOTE,
    array_shape,
    numeric_summary,
    provenance_record,
    provenance_records,
    source_summary,
    stamp_summary,
)


def test_numeric_summary_reports_count_and_range_without_nonfinite_values() -> None:
    summary = numeric_summary([[1.0, float("nan")], [3.0, None]])
    assert summary is not None
    assert summary["count"] == 4
    assert summary["valid"] == 2
    assert summary["min"] == 1.0
    assert summary["max"] == 3.0
    assert summary["median"] == 2.0
    assert numeric_summary(None) is None
    assert numeric_summary([float("nan"), None]) is None


def test_numeric_summary_counts_mixed_values_in_one_pass() -> None:
    values = [
        [3, 1.5, float("inf"), True, None],
        ("4", {"ignored": 2}, float("-inf"), False),
        [],
        [0, 5],
    ]
    assert numeric_summary(iter(values)) == {
        "count": 11,
        "valid": 4,
        "min": 0.0,
        "max": 5.0,
        "median": 2.25,
    }
    assert numeric_summary([False, True, "0", None]) is None


def test_stamp_summary_skips_nulls_but_keeps_other_scalar_labels() -> None:
    tags = [None, [], (0, "middle"), [None, b"opaque", {"label": 1}, ""], None]
    assert stamp_summary(iter(tags)) == {"count": 5, "first": "0", "last": ""}
    assert stamp_summary([None, [None], ()]) is None


def test_stamp_summary_keeps_the_window_not_every_label() -> None:
    tags = [[f"2025-01-01T{hour:02d}:00:00Z" for hour in range(3)] for _ in range(4)]
    assert stamp_summary(tags) == {
        "count": 12,
        "first": "2025-01-01T00:00:00Z",
        "last": "2025-01-01T02:00:00Z",
    }


def test_array_shape_keeps_dimensions_visible() -> None:
    assert array_shape([1.0, 2.0]) == [2]
    assert array_shape([[1.0], [2.0], [3.0]]) == [3, 1]
    assert array_shape([[[1.0, 2.0]]]) == [1, 1, 2]
    assert array_shape(None) == []


def test_source_summary_drops_tag_arrays_and_marks_omissions() -> None:
    tags = ["2025-01-01T00:00:00Z"] * 50
    sources = [
        {
            "data_source": "celestrak",
            "product_id": "SW-All.csv",
            "quality_flags": ["OBS", "unknown"],
            "source_time_tags": tags,
            "file_hash": "abc",
        }
        for _ in range(MAX_SOURCE_RECORDS + 2)
    ]
    summary = source_summary(sources)
    assert len(summary) == MAX_SOURCE_RECORDS + 1
    assert summary[0]["product_id"] == "SW-All.csv"
    assert summary[0]["source_time_tags"] == {
        "count": 50,
        "first": "2025-01-01T00:00:00Z",
        "last": "2025-01-01T00:00:00Z",
    }
    assert summary[-1] == {"omitted": 2}


def big_record() -> dict[str, object]:
    """A section-sized record with the per-point arrays a real run stores."""
    samples, points = 193, 180
    values = [[10.0 + (row % 7) for _ in range(points)] for row in range(samples)]
    tags = [["2025-01-01T00:00:00Z" for _ in range(points)] for _ in range(samples)]
    return {
        "run_id": uuid4(),
        "model_id": "nrlmsis21",
        "model_name": "NRLMSIS 2.1",
        "status": "success",
        "driver_mode": "automatic",
        "provider_id": "pymsis-native",
        "request": {
            "model": "nrlmsis21",
            "driver_mode": "automatic",
            "time_utc": ["2025-01-01T00:00:00Z" for _ in range(samples)],
            "altitude_km": [[400.0 for _ in range(points)] for _ in range(samples)],
            "latitude_deg": [[float(row) for _ in range(points)] for row in range(samples)],
            "longitude_deg": [
                [-180.0 + column for column in range(points)] for _ in range(samples)
            ],
            "quality_policy": {"allow_unknown": True},
            "model_options": {"geomagnetic_activity": "storm"},
        },
        "inputs": [
            {
                "parameter": "ap_history",
                "unit": "index",
                "method": "published 3 h history",
                "source": "celestrak",
                "product_id": "SW-All.csv",
                "quality_flag": "OBS,unknown",
                "actual_driver_values": values,
                "driver_time_tags": tags,
                "source_records": [{"data_source": "celestrak", "source_time_tags": tags}],
            }
        ],
        "calculation_metadata": {"model_name": "NRLMSIS 2.1", "warnings": []},
        "artifacts": [{"path": "/tmp/result.npz", "format": "npz", "sha256": "ab"}],
    }


def test_records_are_summarized_not_shipped_whole() -> None:
    record = big_record()
    raw = len(json.dumps(record, default=str))
    compact = provenance_record(record)
    text = json.dumps(compact, ensure_ascii=False)

    # 原始记录里逐点数组占数 MB；摘要必须小两个数量级以上。
    assert raw > 2_000_000
    assert len(text) < 20_000, len(text)

    request = compact["request"]
    assert request["time_utc"] == {
        "count": 193,
        "first": "2025-01-01T00:00:00Z",
        "last": "2025-01-01T00:00:00Z",
    }
    assert request["longitude_deg"]["min"] == -180.0
    assert request["longitude_deg"]["max"] == -1.0
    assert request["model_options"] == {"geomagnetic_activity": "storm"}

    driver = compact["inputs"][0]
    assert driver["shape"] == [193, 180]
    assert driver["actual_driver_values"]["count"] == 193 * 180
    assert isinstance(driver["actual_driver_values"], dict)
    assert driver["driver_time_tags"]["count"] == 193 * 180
    assert driver["sources"][0]["source_time_tags"]["count"] == 193 * 180
    assert driver["sources"][0]["data_source"] == "celestrak"

    # UUID 与时间戳一律成为字符串，JSON 不再依赖后置转换。
    assert isinstance(compact["run_id"], str)
    assert compact["per_point_arrays"] == "summarized"
    assert compact["note"] == PROVENANCE_NOTE
    assert compact["calculation_metadata"]["model_name"] == "NRLMSIS 2.1"
    assert compact["artifacts"] == [{"path": "/tmp/result.npz", "format": "npz", "sha256": "ab"}]


def test_summary_keeps_scalar_driver_values() -> None:
    record = big_record()
    record["inputs"][0]["actual_driver_values"] = 8.5  # type: ignore[index]
    compact = provenance_record(record)
    driver = compact["inputs"][0]
    assert driver["shape"] == []
    assert math.isclose(driver["actual_driver_values"]["min"], 8.5)


def test_provenance_records_skips_non_mappings() -> None:
    record = big_record()
    assert provenance_records([record, None, "junk"]) == [provenance_record(record)]
    assert provenance_records(None) == []


def test_tmd_time_sampling_preview_retains_method_and_limits_bracket_details():
    rows = [{"time_utc": str(i), "right_weight": 0.5} for i in range(900)]
    method = json.dumps(
        {"method": "physical", "time_sampling": {"cadence_seconds": 60, "brackets": rows}}
    )
    record = {"inputs": [{"parameter": "symh", "method": method}]}
    compact = provenance_record(record)
    result = json.loads(compact["inputs"][0]["method"])
    assert result["method"] == "physical"
    assert result["time_sampling"]["cadence_seconds"] == 60
    assert result["time_sampling"]["brackets"] == {"count": 900, "first": rows[0], "last": rows[-1]}
    assert record["inputs"][0]["method"] == method
