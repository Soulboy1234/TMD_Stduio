"""Download and parsing interfaces shared by data providers."""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from typing import Any, Protocol, runtime_checkable

import httpx

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import DataFormatError, DownloadError
from thermodensity.data.types import Observation, Product, TimeWindow


@dataclass(frozen=True)
class Payload:
    role: str
    url: str
    body: bytes
    headers: Mapping[str, str]


class Fetch(Protocol):
    def __call__(self, url: str, params: Mapping[str, str], role: str) -> Payload: ...


@dataclass(frozen=True)
class ArchiveRequest:
    """One immutable snapshot for the current sync. HTTPS GET unless specified."""

    url: str
    transfer: Callable[[httpx.Timeout, int], Payload] | None = None


@runtime_checkable
class ArchiveProvider(Protocol):
    def archive_request(self, product: Product, window: TimeWindow) -> ArchiveRequest | None: ...


class Provider(Protocol):
    @property
    def products(self) -> tuple[Product, ...]: ...

    def download(
        self, product: Product, window: TimeWindow, fetch: Fetch
    ) -> tuple[Payload, ...]: ...

    def parse(
        self, product: Product, window: TimeWindow, payloads: tuple[Payload, ...]
    ) -> tuple[Observation, ...]: ...


def _retry_after(value: str) -> float | None:
    if value.isascii() and value.isdecimal() and len(value) < 10:
        return float(value)
    try:
        at = parsedate_to_datetime(value)
        if at.tzinfo is not None:
            return max(0.0, (at - datetime.now(UTC)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        pass
    return None


def sync_timeout(settings: AppSettings) -> httpx.Timeout:
    """Bound connection setup separately from reading potentially large responses."""
    return httpx.Timeout(
        settings.sync_timeout_seconds,
        connect=min(settings.sync_connect_timeout_seconds, settings.sync_timeout_seconds),
    )


def download_http(
    client: httpx.Client,
    url: str,
    params: Mapping[str, str],
    role: str,
    max_bytes: int,
    *,
    fixed_url: bool = False,
) -> Payload:
    try:
        with client.stream(
            "GET", url, params=params, follow_redirects=client.follow_redirects and not fixed_url
        ) as response:
            response.raise_for_status()
            if response.status_code == 206:
                raise DownloadError(
                    f"Unexpected partial response from {response.url}", retryable=True
                )
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > max_bytes:
                    raise DownloadError(f"Response exceeds {max_bytes} bytes from {response.url}")
            count = response.headers.get("Content-Length", "")
            actual_size = (
                response.num_bytes_downloaded
                if response.headers.get("Content-Encoding", "identity") != "identity"
                else len(body)
            )
            if count.isascii() and count.isdecimal() and actual_size != int(count):
                raise DownloadError(
                    f"Incomplete response from {response.url}: {actual_size} of {count} bytes",
                    retryable=True,
                )
            return Payload(role, str(response.url), bytes(body), dict(response.headers))
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        raise DownloadError(
            f"HTTP {status} from {error.request.url}",
            retryable=status in (408, 425, 429) or status >= 500,
            retry_after=_retry_after(error.response.headers.get("Retry-After", "")),
        ) from error
    except httpx.TransportError as error:
        raise DownloadError(
            f"{type(error).__name__} from {url}: {error}",
            retryable=True,
            endpoint_unavailable=isinstance(error, (httpx.ConnectTimeout, httpx.ConnectError)),
        ) from error
    except httpx.HTTPError as error:
        raise DownloadError(f"{type(error).__name__} from {url}: {error}") from error


def json_object(payload: Payload) -> dict[str, Any]:
    try:
        parsed = json.loads(payload.body, parse_float=Decimal)
    except (ValueError, UnicodeError) as error:
        raise DataFormatError(f"Invalid JSON from {payload.url}") from error
    if not isinstance(parsed, dict):
        raise DataFormatError(f"Expected a JSON object from {payload.url}")
    return parsed
