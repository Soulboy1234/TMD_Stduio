"""Official OMNIWeb HRO listing transport for the same 1/5 minute OMNI products.

Schema: https://omniweb.gsfc.nasa.gov/form/omni_min.html and html/HROdocum.html.
This changes transport only; fill tokens remain missing, and no time averaging occurs.
"""

import re
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from html import unescape

import httpx

from thermodensity.core.exceptions import DataFormatError
from thermodensity.data.providers.base import Fetch, Payload
from thermodensity.data.quality import normalize
from thermodensity.data.types import EPOCH, Observation, Product, Quality, TimeWindow


@dataclass(frozen=True)
class WebColumn:
    variable: int
    label: str
    unit: str
    fill: str


COLUMNS = {
    "bx_gse": WebColumn(14, "BX, nT (GSE, GSM)", "nT", "9999.99"),
    "bx_gsm": WebColumn(14, "BX, nT (GSE, GSM)", "nT", "9999.99"),
    "by_gse": WebColumn(15, "BY, nT (GSE)", "nT", "9999.99"),
    "bz_gse": WebColumn(16, "BZ, nT (GSE)", "nT", "9999.99"),
    "by_gsm": WebColumn(17, "BY, nT (GSM)", "nT", "9999.99"),
    "bz_gsm": WebColumn(18, "BZ, nT (GSM)", "nT", "9999.99"),
    "sw_speed": WebColumn(21, "Speed, km/s", "km/s", "99999.9"),
    "vx_gse": WebColumn(22, "Vx Velocity, km/s", "km/s", "99999.9"),
    "vy_gse": WebColumn(23, "Vy Velocity, km/s", "km/s", "99999.9"),
    "vz_gse": WebColumn(24, "Vz Velocity, km/s", "km/s", "99999.9"),
    "proton_density": WebColumn(25, "Proton Density, n/cc", "n/cc", "999.99"),
    "proton_temperature": WebColumn(26, "Proton Temperature, K", "K", "9999999"),
    "flow_pressure": WebColumn(27, "Flow Pressure, nPa", "nPa", "99.99"),
    "AE": WebColumn(37, "AE-index, nT", "nT", "99999"),
    "SYM-H": WebColumn(41, "SYM/H, nT", "nT", "99999"),
}
_PRE = re.compile(r"<pre(?:\s[^>]*)?>(.*?)</pre\s*>", re.I | re.S)
_HEADER = re.compile(r"^\s*YYYY\s+DOY\s+HR\s+MN\s+([\d \t]+)$", re.M)


def selected_columns(product: Product) -> tuple[WebColumn, ...]:
    unique = {COLUMNS[name].variable: COLUMNS[name] for name in product.parameters}
    return tuple(unique[k] for k in sorted(unique))


def download_high_res(
    product: Product, window: TimeWindow, fetch: Fetch, endpoint: str
) -> tuple[Payload, ...]:
    minute = product.product_id == "OMNI_HRO_1MIN"
    if product.product_id not in {"OMNI_HRO_1MIN", "OMNI_HRO_5MIN"}:
        raise ValueError("OMNIWeb HRO transport requires an unchanged 1/5-minute product")
    # CGI accepts hour precision, with an inclusive final hour. Parse crops to the
    # exact requested half-open interval; never add the returned padding to coverage.
    params = httpx.QueryParams(
        [
            ("activity", "retrieve"),
            ("res", "min" if minute else "5min"),
            ("spacecraft", "omni_min" if minute else "omni_5min"),
            ("start_date", window.start.strftime("%Y%m%d%H")),
            ("end_date", (window.end - timedelta(microseconds=1)).strftime("%Y%m%d%H")),
            *(("vars", str(c.variable)) for c in selected_columns(product)),
        ]
    )
    return (fetch(endpoint, params, "data"),)


def _label(text: str) -> str:
    return re.sub(r"\s+", "", text).casefold()


def parse_high_res(
    payload: Payload, product: Product, window: TimeWindow
) -> tuple[Observation, ...]:
    columns = selected_columns(product)
    try:
        page = payload.body.decode("utf-8-sig")
        dataset = "omni_min" if product.product_id == "OMNI_HRO_1MIN" else "omni_5min"
        if f"Listing for {dataset} data " not in page:
            raise ValueError(
                "unexpected OMNIWeb dataset (modified/definitive products are not substitutes)"
            )
        blocks = _PRE.findall(page)
        if len(blocks) != 1:
            raise ValueError("expected one OMNIWeb listing")
        listing = unescape(blocks[0])
        header = _HEADER.search(listing)
        if header is None or list(map(int, header[1].split())) != list(range(1, len(columns) + 1)):
            raise ValueError("unexpected YYYY DOY HR MN field order")
        labels = re.findall(r"^\s*(\d+)\s+([^\n]+)$", listing[: header.start()], re.M)
        expected = [(str(i), _label(c.label)) for i, c in enumerate(columns, 1)]
        if [(n, _label(label)) for n, label in labels] != expected:
            raise ValueError("unexpected selected parameters, coordinates or units")
        observations = []
        seen = set()
        by_variable = {c.variable: i for i, c in enumerate(columns)}
        for line in listing[header.end() :].splitlines():
            if not line.strip():
                continue
            row = line.split()
            if len(row) != 4 + len(columns):
                raise ValueError("unexpected data column count")
            year, doy, hour, minute = map(int, row[:4])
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
                c = COLUMNS[name]
                conversion = "NASA OMNIWeb HRO listing; same native product and UTC cadence"
                if name == "bx_gsm":
                    conversion += "; GSE/GSM shared X axis"
                record = normalize(
                    stamp,
                    name,
                    row[4 + by_variable[c.variable]],
                    c.unit,
                    fill=(Decimal(c.fill),),
                    conversion=conversion,
                    raw_time=" ".join(row[:4]),
                )
                if name == "bx_gsm" and record.quality_flag == Quality.VALID:
                    record = replace(record, quality_flag=Quality.DERIVED)
                observations.append(record)
        return tuple(observations)
    except (ValueError, KeyError, UnicodeError, OverflowError) as error:
        raise DataFormatError(f"Invalid OMNIWeb HRO listing from {payload.url}: {error}") from error
