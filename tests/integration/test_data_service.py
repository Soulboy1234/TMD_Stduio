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
    assert "SOLFSMY.TXT" in catalog and "DTCFILE.TXT" in catalog
    assert main(["sync", "gfz", "Ap", "2024-01-01T00:00:00Z", "2024-01-02T00:00:00Z"]) == 1
    capture = capsys.readouterr()
    assert "missing Ap" in capture.out and "Coverage incomplete" in capture.out
    assert (tmp_path / "db" / "thermodensity.duckdb").exists()


def test_data_cli_retries_both_set_products_with_original_window(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    import httpx

    from thermodensity.app.data_cli import main
    from thermodensity.data.providers.jb2008_drivers import JB2008DriverProvider

    fixtures = Path(__file__).parents[1] / "fixtures" / "space_weather"
    bodies = {
        "SOLFSMY.TXT": (fixtures / "solfsmy_sample.txt").read_bytes(),
        "DTCFILE.TXT": (fixtures / "dtcfile_sample.txt").read_bytes(),
    }
    calls = []

    def fetch(request):
        product = next(name for name in bodies if request.url.path.endswith(name))
        calls.append(product)
        return httpx.Response(200, content=bodies[product])

    real_client = httpx.Client

    def client(**kwargs):
        return real_client(transport=httpx.MockTransport(fetch), **kwargs)

    monkeypatch.setenv("THERMODENSITY_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr("thermodensity.app.data_cli.httpx.Client", client)
    repository = ObservationRepository(tmp_path / "db" / "thermodensity.duckdb")
    window = TimeWindow(T0, T0 + DAY)
    old_jobs = []
    for product in JB2008DriverProvider().products:
        job = repository.start_job(product, window, T0)
        repository.fail_job(job, T0, 1, "synthetic failed SET task")
        old_jobs.append((job, product))

    for job, product in old_jobs:
        assert main(["retry", str(job)]) == 0
        output = capsys.readouterr().out
        assert "Coverage complete" in output
        assert repository.download_jobs(job_id=job).iloc[0].status == "failed"
        rows = repository.query(window, source=product.source, product_id=product.product_id)
        assert not rows.empty
        assert rows.time_utc.min().to_pydatetime() >= window.start
        assert rows.time_utc.max().to_pydatetime() < window.end

    assert calls == ["SOLFSMY.TXT", "DTCFILE.TXT"]


def test_desktop_series_breaks_at_missing_bin(tmp_path, monkeypatch):
    from datetime import UTC, datetime

    import pandas as pd

    from thermodensity.core.config import AppSettings
    from thermodensity.services.desktop_data import DesktopDataService

    service = DesktopDataService(AppSettings(data_root=tmp_path))
    times = pd.to_datetime(["2025-01-01T00:00Z", "2025-01-01T02:00Z"], utc=True)
    rows = pd.DataFrame(
        {
            "time_utc": times,
            "parameter": ["Dst"] * 2,
            "value": [-32, -27],
            "source": ["kyoto"] * 2,
            "product_id": ["hour_dst"] * 2,
            "cadence_seconds": [3600] * 2,
            "unit": ["nT"] * 2,
        }
    )
    monkeypatch.setattr(service.data, "query_dataframe", lambda *_args, **_kwargs: rows)
    window = TimeWindow(datetime(2025, 1, 1, tzinfo=UTC), datetime(2025, 1, 2, tzinfo=UTC))
    result = service.browse(window, {"parameters": ["Dst"]})
    (series,) = result.series
    assert [stamp.hour for stamp in series.times] == [0, 1, 2]
    assert pd.isna(series.values[1])
    assert result.records is rows


def test_browse_plots_every_row_of_the_window(tmp_path, monkeypatch):
    """A long window must keep its tail: no global head() may cut the chart."""
    from datetime import UTC, datetime

    import pandas as pd

    from thermodensity.core.config import AppSettings
    from thermodensity.services.desktop_data import DesktopDataService

    service = DesktopDataService(AppSettings(data_root=tmp_path))
    stamps = pd.date_range("2025-01-01T00:00Z", periods=100_010, freq="min")
    rows = pd.DataFrame(
        {
            "time_utc": stamps,
            "parameter": ["Dst"] * len(stamps),
            "value": range(len(stamps)),
            "source": ["kyoto"] * len(stamps),
            "product_id": ["hour_dst"] * len(stamps),
            "cadence_seconds": [60] * len(stamps),
            "unit": ["nT"] * len(stamps),
        }
    )
    monkeypatch.setattr(service.data, "query_dataframe", lambda *_args, **_kwargs: rows)
    window = TimeWindow(datetime(2025, 1, 1, tzinfo=UTC), datetime(2025, 1, 31, tzinfo=UTC))

    result = service.browse(window, {"parameters": ["Dst"]})

    (series,) = result.series
    assert len(series.values) == len(stamps)
    assert series.times[-1] == stamps[-1]
    assert result.plotted == len(stamps)


def test_browse_orders_series_by_requested_parameters(tmp_path, monkeypatch):
    """Rows follow the user's parameter order, not the query's group order."""
    from datetime import UTC, datetime

    import pandas as pd

    from thermodensity.core.config import AppSettings
    from thermodensity.services.desktop_data import DesktopDataService

    service = DesktopDataService(AppSettings(data_root=tmp_path))
    stamps = pd.to_datetime(["2025-01-01T00:00Z", "2025-01-01T01:00Z"], utc=True)
    rows = pd.DataFrame(
        {
            "time_utc": list(stamps) * 2,
            "parameter": ["Kp", "Kp", "Dst", "Dst"],
            "value": [1, 2, -3, -4],
            "source": ["gfz", "gfz", "kyoto", "kyoto"],
            "product_id": ["Kp", "Kp", "hour_dst", "hour_dst"],
            "cadence_seconds": [3600] * 4,
            "unit": ["index", "index", "nT", "nT"],
        }
    )
    monkeypatch.setattr(service.data, "query_dataframe", lambda *_args, **_kwargs: rows)
    window = TimeWindow(datetime(2025, 1, 1, tzinfo=UTC), datetime(2025, 1, 2, tzinfo=UTC))

    result = service.browse(window, {"parameters": ["Dst", "Kp"]})

    assert [series.parameter for series in result.series] == ["Dst", "Kp"]
