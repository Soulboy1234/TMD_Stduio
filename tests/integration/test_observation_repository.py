from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

import duckdb
import pytest

from thermodensity.core.exceptions import StorageError
from thermodensity.data.ingestion.archive import store_raw
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.types import Observation, ProcessingLevel, Product, Quality, TimeWindow

T0 = datetime(2024, 1, 1, tzinfo=UTC)
HOUR = timedelta(hours=1)
PRODUCT = Product("kyoto", "hour_dst", 3600, ("Dst",), timedelta(days=7))


def test_revisions_duplicates_reversions_and_persistence(tmp_path: Path) -> None:
    db = tmp_path / "observations.duckdb"
    repo = ObservationRepository(db)
    interval = TimeWindow(T0, T0 + HOUR)

    for i, (value, level, version) in enumerate(
        [
            (-5, "provisional", "1"),
            (-5, "provisional", "1"),
            (-7, "definitive", "2"),
            (-10, "provisional", "1"),
            (-9, "definitive", "3"),
            (-7, "definitive", "3"),
        ],
    ):
        end = T0 + (i + 2) * HOUR
        job = repo.start_job(PRODUCT, interval, end - HOUR)
        observation = Observation(
            T0,
            "Dst",
            value,
            str(value),
            "nT",
            "identity",
            Quality.VALID,
            ProcessingLevel(level),
            version,
        )
        digest = sha256(str(value).encode()).hexdigest()
        repo.complete_job(
            job,
            PRODUCT,
            interval,
            (observation,),
            (
                store_raw(
                    tmp_path,
                    PRODUCT,
                    "data",
                    f"https://example.test/{value}",
                    str(value).encode(),
                    {},
                    end,
                ),
            ),
            end,
            1,
        )

    repo = ObservationRepository(db)
    assert repo.query(interval)["value"].tolist() == [-7.0]
    with duckdb.connect(str(db)) as connection:
        assert connection.execute(
            "SELECT count(*) FROM thermodensity.observation_revisions"
        ).fetchone() == (5,)
        assert connection.execute(
            "SELECT count(*) FROM thermodensity.download_jobs WHERE status = 'success'"
        ).fetchone() == (6,)
        assert connection.execute(
            "SELECT count(*) FROM thermodensity.raw_files WHERE sha256 = ?", [digest]
        ).fetchone() == (1,)


def test_duplicate_conflict_leaves_no_observations(tmp_path: Path) -> None:
    repo = ObservationRepository(tmp_path / "rollback.duckdb")
    interval = TimeWindow(T0, T0 + HOUR)
    job = repo.start_job(PRODUCT, interval, T0)
    artifact = store_raw(tmp_path, PRODUCT, "data", "https://example.test/", b"test", {}, T0)
    rows = (
        Observation(T0, "Dst", -1, "-1", "nT", "identity", Quality.VALID),
        Observation(T0, "Dst", -2, "-2", "nT", "identity", Quality.VALID),
    )
    with pytest.raises(StorageError, match="Conflicting"):
        repo.complete_job(job, PRODUCT, interval, rows, (artifact,), T0 + HOUR, 1)
    assert repo.query(interval).empty
    repo.fail_job(job, T0 + HOUR, 1, "conflict", (artifact,))
    with duckdb.connect(str(repo.database_path)) as connection:
        assert connection.execute("SELECT status FROM thermodensity.download_jobs").fetchone() == (
            "failed",
        )
        assert connection.execute(
            "SELECT count(*) FROM thermodensity.download_job_files"
        ).fetchone() == (1,)
