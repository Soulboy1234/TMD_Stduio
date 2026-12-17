"""Strict parsing shared by native OMNIWeb hourly and high-resolution listings."""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from html import unescape

import httpx

from thermodensity.core.exceptions import DataFormatError
from thermodensity.data.providers.base import Fetch, Payload
from thermodensity.data.quality import normalize
from thermodensity.data.types import EPOCH, Observation, Product, Quality, TimeWindow

_PRE = re.compile(r"<pre(?:\s[^>]*)?>(.*?)</pre\s*>", re.I | re.S)
_DATASET = re.compile(r"Listing\s+for\s+(\S+)\s+data\b", re.I)
_HOURLY_HEADER = re.compile(r"^\s*YEAR\s+DOY\s+HR\s+([\d \t]+)$", re.M)
_MINUTE_HEADER = re.compile(r"^\s*YYYY\s+DOY\s+HR\s+MN\s+([\d \t]+)$", re.M)


@dataclass(frozen=True)
class WebColumn:
    variable: int
    label: str
    unit: str
    fill: str
    transform: Callable[[float], float] = float


def _label(text: str) -> str:
    return re.sub(r"\s+", "", text).casefold()


@dataclass(frozen=True)
class WebListing:
    dataset: str
    resolution: str
    fields: Mapping[str, WebColumn]

    @property
    def hourly(self) -> bool:
        return self.resolution == "hour"

    def _columns(self, product: Product) -> list[WebColumn]:
        unique = {self.fields[name].variable: self.fields[name] for name in product.parameters}
        return [unique[k] for k in sorted(unique)]

    def download(
        self, product: Product, window: TimeWindow, fetch: Fetch, endpoint: str
    ) -> tuple[Payload, ...]:
        # The CGI end day (hour for HRO) is inclusive. The parser removes padding.
        fmt = "%Y%m%d" if self.hourly else "%Y%m%d%H"
        params = httpx.QueryParams(
            [
                ("activity", "retrieve"),
                ("res", self.resolution),
                ("spacecraft", self.dataset),
                ("start_date", window.start.strftime(fmt)),
                ("end_date", (window.end - timedelta(microseconds=1)).strftime(fmt)),
                *(("vars", str(c.variable)) for c in self._columns(product)),
            ]
        )
        return (fetch(endpoint, params, "data"),)

    def _rows(self, page: str, columns: list[WebColumn]) -> list[str]:
        if _DATASET.findall(page) != [self.dataset]:
            raise ValueError(f"expected one OMNIWeb {self.dataset} dataset")
        blocks = _PRE.findall(page)
        if len(blocks) != 1:
            raise ValueError("expected one OMNIWeb listing")
        listing = unescape(blocks[0])
        header = (_HOURLY_HEADER if self.hourly else _MINUTE_HEADER).search(listing)
        if header is None or list(map(int, header[1].split())) != list(range(1, len(columns) + 1)):
            raise ValueError("unexpected timestamp or field order")
        labels = re.findall(r"^\s*(\d+)\s+([^\n]+)$", listing[: header.start()], re.M)
        expected = [(str(i), _label(c.label)) for i, c in enumerate(columns, 1)]
        if [(n, _label(label)) for n, label in labels] != expected:
            raise ValueError("unexpected selected parameters, coordinates or units")
        return listing[header.end() :].splitlines()

    def parse(
        self, payload: Payload, product: Product, window: TimeWindow
    ) -> tuple[Observation, ...]:
        columns = self._columns(product)
        offset = 3 if self.hourly else 4
        by_variable = {c.variable: i for i, c in enumerate(columns, offset)}
        source = "OMNI2 hourly" if self.hourly else "HRO"
        observations = []
        seen = set()
        try:
            for line in self._rows(payload.body.decode("utf-8-sig"), columns):
                if not line.strip():
                    continue
                row = line.split()
                if len(row) != offset + len(columns):
                    raise ValueError("unexpected data column count")
                year, doy, hour = map(int, row[:3])
                minute = 0 if self.hourly else int(row[3])
                day = datetime(year, 1, 1, tzinfo=UTC) + timedelta(days=doy - 1)
                if day.year != year or doy < 1 or not 0 <= hour < 24 or not 0 <= minute < 60:
                    raise ValueError("invalid UTC label")
                stamp = day + timedelta(hours=hour, minutes=minute)
                if (stamp - EPOCH) % product.step or stamp in seen:
                    raise ValueError("off-cadence or duplicate UTC label")
                seen.add(stamp)
                if not window.contains(stamp):
                    continue
                for name in product.parameters:
                    c = self.fields[name]
                    conversion = (
                        f"NASA OMNIWeb {source} listing; same native product and UTC cadence"
                    )
                    if name == "bx_gsm":
                        conversion += "; GSE/GSM shared X axis"
                    elif name == "Kp":
                        conversion += "; OMNI x10 encoding to Kp thirds"
                    record = normalize(
                        stamp,
                        name,
                        row[by_variable[c.variable]],
                        c.unit,
                        fill=(Decimal(c.fill),),
                        conversion=conversion,
                        transform=c.transform,
                        raw_time=" ".join(row[:offset]),
                    )
                    if name == "bx_gsm" and record.quality_flag == Quality.VALID:
                        record = replace(record, quality_flag=Quality.DERIVED)
                    observations.append(record)
            return tuple(observations)
        except (ValueError, KeyError, UnicodeError, OverflowError) as error:
            raise DataFormatError(
                f"Invalid OMNIWeb {source} listing from {payload.url}: {error}"
            ) from error
