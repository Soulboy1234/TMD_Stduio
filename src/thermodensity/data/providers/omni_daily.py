"""The native OMNIWeb daily adjusted F10.7 listing."""

import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from html import unescape

from thermodensity.core.exceptions import DataFormatError
from thermodensity.data.providers.base import Fetch, Payload
from thermodensity.data.providers.spdf import DAILY_ARCHIVE
from thermodensity.data.quality import normalize
from thermodensity.data.types import Observation, Product, TimeWindow

DAILY_ENDPOINT = "https://omniweb.gsfc.nasa.gov/cgi/nx1.cgi"
DAILY_PRODUCT = Product("omni", "omni2_daily", 86400, ("F10.7",), timedelta(days=31))
_PRE = re.compile(r"<pre(?:\s[^>]*)?>(.*?)</pre\s*>", re.I | re.S)
_DATASET = re.compile(r"Listing\s+for\s+(\S+)\s+data\b", re.I)
_PARAMETER = re.compile(
    r"\s*Selected\s+parameters:\s*1\s+(?:f10\.7_index|Solar\s+index\s+F10\.7)\s*", re.I
)
_HEADER = re.compile(r"^\s*(?:YEAR|YYYY)\s+(?:DOY|DDD)\s+(?:HR|HH)\s+1\s*$", re.I | re.M)


def download_daily(window: TimeWindow, fetch: Fetch, endpoint: str) -> tuple[Payload, ...]:
    return (
        fetch(
            endpoint,
            {
                "activity": "retrieve",
                "res": "daily",
                "spacecraft": "omni2_daily",
                "start_date": window.start.strftime("%Y%m%d"),
                "end_date": (window.end - timedelta(days=1)).strftime("%Y%m%d"),
                "vars": "50",
            },
            "data",
        ),
    )


def _parse_archive(payload: Payload, window: TimeWindow) -> tuple[Observation, ...]:
    # OMNI2 daily file, not the extended, hourly or 27-day file. Word 51
    # (F5.1, one-based columns 300–304) corresponds to OMNIWeb variable 50.
    previous: datetime | None = None
    result = []
    for line in payload.body.decode("ascii").splitlines():
        words = line.split()
        if len(line) != 327 or len(words) != 55 or words[2] != "0":
            raise ValueError("expected a 55-word OMNI2 daily record at 00 UTC")
        year, doy = map(int, words[:2])
        date = datetime(year, 1, 1, tzinfo=UTC) + timedelta(days=doy - 1)
        if date.year != year or (previous and date != previous + DAILY_PRODUCT.step):
            raise ValueError("invalid or nonconsecutive OMNI2 daily dates")
        previous = date
        value = words[50]
        if line[299:304].strip() != value or not re.fullmatch(r"[0-9]{1,3}\.[0-9]", value):
            raise ValueError("invalid daily F10.7 field")
        if window.contains(date):
            result.append(
                normalize(
                    date,
                    "F10.7",
                    value,
                    "sfu",
                    fill=(Decimal("999.9"),),
                    raw_time=" ".join(words[:3]),
                    conversion="NASA SPDF omni_01_av.dat word 51, 1 AU adjusted F10.7 (sfu)",
                )
            )
    if previous is None:
        raise ValueError("empty OMNI2 daily file")
    return tuple(result)


def parse_daily(payload: Payload, window: TimeWindow) -> tuple[Observation, ...]:
    try:
        if payload.url == DAILY_ARCHIVE:
            return _parse_archive(payload, window)
        page = payload.body.decode("utf-8-sig")
        if _DATASET.findall(page) != [DAILY_PRODUCT.product_id]:
            raise ValueError("expected one OMNIWeb omni2_daily dataset")
        blocks = _PRE.findall(page)
        if len(blocks) != 1:
            raise ValueError("expected one OMNIWeb daily listing")
        listing = unescape(blocks[0])
        header = _HEADER.search(listing)
        if header is None or not _PARAMETER.fullmatch(listing[: header.start()]):
            raise ValueError("expected only OMNIWeb daily F10.7 (variable 50)")
        observations = []
        seen: set[datetime] = set()
        for line in listing[header.end() :].splitlines():
            if not line.strip():
                continue
            year, doy, hour, value = line.split()
            year_number = int(year)
            date = datetime(year_number, 1, 1, tzinfo=UTC) + timedelta(days=int(doy) - 1)
            if date.year != year_number or int(hour) != 0 or not window.contains(date):
                raise ValueError(f"invalid daily date {year} {doy} {hour}")
            if date in seen:
                raise ValueError(f"duplicate daily date {date.date()}")
            seen.add(date)
            observations.append(
                normalize(
                    date,
                    "F10.7",
                    value,
                    "sfu",
                    fill=(Decimal("999.9"),),
                    raw_time=f"{year} {doy} {hour}",
                    conversion="OMNIWeb omni2_daily variable 50, 1 AU adjusted F10.7 (sfu)",
                )
            )
        return tuple(observations)
    except (ValueError, OverflowError) as error:
        raise DataFormatError(
            f"Invalid OMNIWeb daily listing from {payload.url}: {error}"
        ) from error
