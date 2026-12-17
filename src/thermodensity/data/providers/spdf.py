"""The public SPDF OMNI daily file, using explicit FTPS with private data transfer."""

import ssl
from contextlib import closing
from ftplib import FTP_TLS, all_errors, error_temp

import httpx

from thermodensity.core.exceptions import DownloadError
from thermodensity.core.operation import checkpoint
from thermodensity.data.providers.base import Payload

_HOST = "spdf.gsfc.nasa.gov"
_PATH = "/pub/data/omni/low_res_omni/omni_01_av.dat"
DAILY_ARCHIVE = f"ftps://{_HOST}:21{_PATH}"


def download_daily_archive(timeout: httpx.Timeout, max_bytes: int) -> Payload:
    body = bytearray()
    connected = False
    try:
        # Close directly on cancellation rather than waiting for a QUIT reply mid-transfer.
        with closing(FTP_TLS(context=ssl.create_default_context(), timeout=timeout.connect)) as ftp:
            ftp.connect(_HOST)
            ftp.login()  # FTP_TLS negotiates AUTH TLS before anonymous login.
            ftp.prot_p()
            connected = True
            checkpoint()
            ftp.voidcmd("TYPE I")
            size = ftp.size(_PATH)
            if size is None or not 0 < size <= max_bytes:
                raise DownloadError(f"Invalid OMNI archive size {size} (limit {max_bytes})")
            ftp.timeout = timeout.read

            def receive(block: bytes) -> None:
                checkpoint()
                if len(body) + len(block) > size:
                    raise DownloadError(f"OMNI archive exceeds declared size {size}")
                body.extend(block)

            ftp.retrbinary(f"RETR {_PATH}", receive, blocksize=65536)
    except all_errors as error:
        transient = isinstance(error, (OSError, EOFError, error_temp))
        raise DownloadError(
            f"{type(error).__name__} from {DAILY_ARCHIVE}: {error}",
            retryable=transient,
            endpoint_unavailable=not connected and isinstance(error, OSError),
        ) from error
    if len(body) != size:
        raise DownloadError(f"Incomplete OMNI archive: {len(body)} of {size} bytes", retryable=True)
    return Payload("data", DAILY_ARCHIVE, bytes(body), {"content-type": "text/plain"})
