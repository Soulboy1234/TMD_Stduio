"""Synthetic observation exports must never overwrite earlier files."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from conftest import wait_job

from thermodensity.services.desktop_data import BrowseResult, DesktopDataService


def series(hour):
    return BrowseResult(
        pd.DataFrame({"time_utc": [f"2025-01-01T{hour:02}:00:00Z"], "Kp": [hour + 3]}), (), 1
    )


def test_same_second_exports_and_explicit_existing_file(console_factory, monkeypatch):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2025, 1, 1, tzinfo=UTC)

    monkeypatch.setattr("thermodensity.web.state.datetime", Frozen)
    console = console_factory()

    def export(payload):
        code, ticket = console.client.post("/api/browse/export", payload)
        assert code == 202
        return wait_job(console.client, ticket["id"])

    paths = []
    for hour in (0, 3):
        console.state.browse_result = series(hour)
        job = export({})
        assert job["status"] == "completed"
        paths.append(Path(job["result"]["path"]))
    assert paths[0] != paths[1]
    for path, hour in zip(paths, (0, 3), strict=True):
        assert path.parent == console.state.settings.data_root / "exports"
        assert path.name.startswith("observations-20250101T000000Z")
        pd.testing.assert_frame_equal(pd.read_csv(path), series(hour).records)
    first = paths[0].read_bytes()
    rejected = export({"path": str(paths[0])})
    assert rejected["status"] == "failed" and "已存在" in rejected["error"]
    assert paths[0].read_bytes() == first


def test_concurrent_csv_publish_has_exactly_one_winner(tmp_path):
    path = tmp_path / "choice.csv"

    def write(hour):
        try:
            assert DesktopDataService.export_csv(path, series(hour)) == path
            return hour
        except FileExistsError:
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        winners = [n for n in pool.map(write, (0, 3, 6, 9)) if n is not None]
    assert len(winners) == 1
    pd.testing.assert_frame_equal(pd.read_csv(path), series(winners[0]).records)
    assert list(tmp_path.iterdir()) == [path]


def test_csv_staging_failure_never_publishes_partial_file(tmp_path, monkeypatch):
    import pytest

    def interrupted(_frame, path, **_kwargs):
        path.write_text("partial")
        raise OSError("synthetic out of space")

    monkeypatch.setattr(pd.DataFrame, "to_csv", interrupted)
    with pytest.raises(OSError, match="out of space"):
        DesktopDataService.export_csv(tmp_path / "choice.csv", series(3))
    assert not list(tmp_path.iterdir())
