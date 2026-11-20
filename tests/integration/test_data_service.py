from datetime import UTC, datetime, timedelta
from pathlib import Path

from thermodensity.data.ingestion.archive import store_raw
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.types import Observation, Product, Quality, TimeWindow
from thermodensity.services.data_service import DataService

T0 = datetime(2024, 1, 1, tzinfo=UTC)
DAY = timedelta(days=1)


def test_dataframe_and_xarray_filters_preserve_time_series_identity(tmp_path: Path) -> None:
    repo = ObservationRepository(tmp_path / "service.duckdb")
    window = TimeWindow(T0, T0 + DAY)
    for product, name, value in [
        (Product("gfz", "Ap", 86400, ("Ap",), DAY), "Ap", 6),
        (Product("gfz", "ap", 10800, ("ap",), DAY), "ap", 7),
        (Product("kyoto", "hour_dst", 3600, ("Dst",), DAY), "Dst", -12),
    ]:
        job = repo.start_job(product, window, T0)
        raw = store_raw(tmp_path, product, "data", "https://example.test", b"a", {}, T0)
        repo.complete_job(
            job,
            product,
            window,
            (Observation(T0, name, value, str(value), "index", "identity", Quality.VALID),),
            (raw,),
            T0,
            1,
        )

    service = DataService(repo)
    frame = service.query_dataframe(window, source="gfz")
    assert set(frame.parameter) == {"Ap", "ap"}
    assert set(frame.cadence_seconds) == {10800, 86400}
    assert frame.time_utc.iloc[0].utcoffset() == timedelta()
    daily = service.query_dataframe(window, source="gfz", parameters=("Ap",), cadence_seconds=86400)
    assert daily.value.tolist() == [6]
    assert daily.iloc[0].raw_path.startswith("raw/gfz/Ap/")
    result = service.query_xarray(window, cadence_seconds=3600)
    assert result.sizes == {"observation": 1}
    assert result["time_utc"].dtype.kind == "M"
    assert result["time_utc"].attrs["timezone"] == "UTC"
    assert result["parameter"].values.tolist() == ["Dst"]
    assert result["value"].values.tolist() == [-12]
    assert result["unit"].values.tolist() == ["nT"]
    assert service.query_xarray(window, source="missing").sizes == {"observation": 0}


def test_data_cli_catalog_and_offline_missing(tmp_path: Path, monkeypatch, capsys) -> None:
    from thermodensity.app.data_cli import main

    monkeypatch.setenv("THERMODENSITY_DATA_ROOT", str(tmp_path))
    assert main(["catalog"]) == 0
    catalog = capsys.readouterr().out
    assert "omni2_daily" in catalog and "min_asysym" in catalog
    assert "SOLFSMY" not in catalog
    assert main(["sync", "gfz", "Ap", "2024-01-01T00:00:00Z", "2024-01-02T00:00:00Z"]) == 1
    capture = capsys.readouterr()
    assert "missing Ap" in capture.out and "Coverage incomplete" in capture.out
    assert (tmp_path / "db" / "thermodensity.duckdb").exists()
