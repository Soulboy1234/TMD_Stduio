"""Offline OMNI daily archive tests, with synthetic fixed-width rows and FTPS."""

import ssl
from datetime import UTC, datetime, timedelta
from threading import Event

import httpx
import pytest

from thermodensity.core.exceptions import DataFormatError, DownloadError, SimulationCancelled
from thermodensity.core.operation import operation_context
from thermodensity.data.providers.base import Payload
from thermodensity.data.providers.omni import OmniProvider
from thermodensity.data.providers.omni_daily import DAILY_PRODUCT, parse_daily
from thermodensity.data.providers.spdf import DAILY_ARCHIVE, download_daily_archive
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.synchronization import DataSynchronizationService, SyncMode, SyncPolicy
from thermodensity.data.types import Quality, TimeWindow

START = datetime(2024, 2, 29, tzinfo=UTC)
DAY = timedelta(days=1)


def line(day, flux="153.2", hour=0):
    # Synthetic 55-word record. Word 51 is F10.7, words 50 and 52 must not leak in.
    left = f"2024{day:4d}{hour:3d} 2468 99 99" + " 1" * 43 + "  12"
    return left.ljust(298) + f"{flux:>6}  22.0  -101    92  4.2\n"


BODY = (line(59) + line(60) + line(61, "999.9") + line(62)).encode()


class FakeFTP:
    secure = False
    size_value = len(BODY)
    response = BODY

    def __init__(self, *, context, timeout):
        assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
        assert timeout == 6

    def close(self):
        pass

    def connect(self, host):
        assert host == "spdf.gsfc.nasa.gov"

    def login(self):
        pass

    def prot_p(self):
        self.secure = True

    def voidcmd(self, command):
        assert command == "TYPE I"

    def size(self, name):
        assert name == "/pub/data/omni/low_res_omni/omni_01_av.dat"
        return self.size_value

    def retrbinary(self, command, callback, **kwargs):
        assert command == "RETR /pub/data/omni/low_res_omni/omni_01_av.dat"
        assert self.secure
        callback(self.response)


def test_daily_failover_respects_disjoint_windows_and_archives_once(tmp_path, monkeypatch):
    calls = []

    def handler(request):
        calls.append(request.url.host)
        raise httpx.ConnectTimeout("fixture TLS timeout", request=request)

    def ftp(**kwargs):
        calls.append("ftps")
        return FakeFTP(**kwargs)

    monkeypatch.setattr("thermodensity.data.providers.spdf.FTP_TLS", ftp)
    repository = ObservationRepository(tmp_path / "test.duckdb")
    with httpx.Client(
        transport=httpx.MockTransport(handler), timeout=httpx.Timeout(25, connect=6)
    ) as client:
        service = DataSynchronizationService(
            repository,
            tmp_path,
            client,
            (OmniProvider(),),
            policy=SyncPolicy(min_request_interval=0, max_attempts=1),
        )
        window = TimeWindow(START, START + 3 * DAY)
        seed = service.synchronize(
            DAILY_PRODUCT, TimeWindow(START + DAY, START + 2 * DAY), mode=SyncMode.MANUAL
        )
        assert seed.jobs[0].rows == 1 and not seed.after.complete
        filled = service.synchronize(DAILY_PRODUCT, window, mode=SyncMode.ONLINE)
        assert [j.rows for j in filled.jobs] == [1, 1]
        assert [j.attempts for j in filled.jobs] == [1, 0]
        assert sorted(repository.download_jobs().attempts) == [0, 1, 1]
        assert calls == ["omniweb.gsfc.nasa.gov", "ftps"] * 2
        assert not service.synchronize(DAILY_PRODUCT, window, mode=SyncMode.ONLINE).jobs
    saved = repository.query(window, revisions=True).sort_values("time_utc")
    assert saved.quality_flag.tolist() == [Quality.VALID, Quality.FILL_VALUE, Quality.VALID]
    assert saved.iloc[0].value == 153.2 and saved.iloc[0].unit == "sfu"
    assert saved.iloc[1].raw_value == "999.9"
    assert len(set(saved.job_id)) == 3 and len(set(saved.sha256)) == 1
    assert set(saved.source_url) == {DAILY_ARCHIVE}
    assert (tmp_path / saved.iloc[0].raw_path).read_bytes() == BODY


@pytest.mark.parametrize(
    "bad",
    [
        line(60, hour=12),
        line(60) + line(60),
        line(60) + line(62),
        line(367),
        line(60, "broken"),
        line(60)[:-3],
        "not data",
        "",
    ],
)
def test_bad_daily_file_rejected(bad):
    with pytest.raises(DataFormatError, match="OMNI"):
        parse_daily(
            Payload("data", DAILY_ARCHIVE, bad.encode(), {}), TimeWindow(START, START + DAY)
        )


@pytest.mark.parametrize("size", [None, 0, 2, len(BODY) + 1, 100000])
def test_invalid_or_truncated_transfer_size(monkeypatch, size):
    monkeypatch.setattr("thermodensity.data.providers.spdf.FTP_TLS", FakeFTP)
    monkeypatch.setattr(FakeFTP, "size_value", size)
    with pytest.raises(DownloadError):
        download_daily_archive(httpx.Timeout(25, connect=6), 4096)


def test_ftps_cancel_and_connection_error(monkeypatch):
    monkeypatch.setattr("thermodensity.data.providers.spdf.FTP_TLS", FakeFTP)
    event = Event()

    def connect(self, host):
        raise TimeoutError("synthetic")

    monkeypatch.setattr(FakeFTP, "connect", connect)
    with pytest.raises(DownloadError) as failure:
        download_daily_archive(httpx.Timeout(25, connect=6), 4096)
    assert failure.value.retryable and failure.value.endpoint_unavailable
    monkeypatch.setattr(FakeFTP, "connect", lambda *_: None)

    def cancel(self, command, callback, **kwargs):
        event.set()
        callback(BODY)

    monkeypatch.setattr(FakeFTP, "retrbinary", cancel)
    with operation_context(None, event), pytest.raises(SimulationCancelled):
        download_daily_archive(httpx.Timeout(25, connect=6), 4096)
