"""Opt-in SET driver snapshot interface. No model calculation or index derivation."""

import re
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from thermodensity.core.exceptions import DataFormatError
from thermodensity.data.providers.base import Fetch, Payload
from thermodensity.data.quality import normalize
from thermodensity.data.types import EPOCH, Observation, Product, Quality, TimeWindow

ENDPOINT = "https://sol.spacenvironment.net/JB2008/indices"
_SOLAR = ("F10.7", "F10.7_81d", "S10.7", "S10.7_81d", "M10.7", "M10.7_81d", "Y10.7", "Y10.7_81d")
_SOLFSMY = Product("jb2008", "SOLFSMY.TXT", 86400, _SOLAR, timedelta(days=31))
_DTCFILE = Product("jb2008", "DTCFILE.TXT", 3600, ("dTc",), timedelta(days=31))


def _day(year_text: str, doy_text: str) -> datetime:
    year, doy = int(year_text), int(doy_text)
    result = datetime(year, 1, 1, tzinfo=UTC) + timedelta(days=doy - 1)
    if result.year != year:
        raise ValueError("day of year outside the stated year")
    return result


def _solar(parts: list[str], window: TimeWindow, release: str | None) -> Iterator[Observation]:
    if len(parts) not in (11, 12):
        raise ValueError("expected year, day, Julian date, eight indices and optional source flag")
    day = _day(*parts[:2])
    julian = Decimal(parts[2])
    midnight_jd = Decimal("2440587.5") + (day - EPOCH).days
    if not midnight_jd <= julian < midnight_jd + 1:
        raise ValueError("Julian date disagrees with year/day")
    if window.contains(day):
        codes = parts[11] if len(parts) == 12 else None
        if codes is not None and not re.fullmatch(r"[0-9A-F]{4}", codes):
            raise ValueError("invalid SET Ssrc flag")
        for i, (field, value) in enumerate(zip(_SOLAR, parts[3:11], strict=True)):
            code = codes[i // 2] if codes is not None else None
            row = normalize(
                day,
                field,
                value,
                "sfu",
                version=release,
                source_flag=code,
                raw_time=" ".join(parts[:3]),
            )
            # The Ssrc code identifies the daily index, while the 81-day
            # average only has a release and the corresponding daily flag.
            filled = code in ("0", "F") or (i, code) in ((0, "5"), (4, "6"))
            if i % 2 == 0 and filled and row.quality_flag == Quality.VALID:
                row = replace(row, quality_flag=Quality.INTERPOLATED)
            yield row


def _dtc(parts: list[str], window: TimeWindow) -> Iterator[Observation]:
    if len(parts) != 27 or parts[0] != "DTC":
        raise ValueError("expected DTC, year, day and 24 hourly temperatures")
    day = _day(*parts[1:3])
    for hour, value in enumerate(parts[3:]):
        time = day + timedelta(hours=hour)
        if window.contains(time):
            if not value.lstrip("-+").isdigit():
                raise ValueError("hourly dTc must be integer-valued")
            yield normalize(time, "dTc", value, "K", raw_time=f"{parts[1]} {parts[2]} {hour:02d}")


class JB2008DriverProvider:
    """Parses local snapshots or downloads a complete source file when called explicitly."""

    def __init__(self, endpoint: str = ENDPOINT) -> None:
        self.endpoint = endpoint.rstrip("/")

    @property
    def products(self) -> tuple[Product, ...]:
        return _SOLFSMY, _DTCFILE

    def download(self, product: Product, window: TimeWindow, fetch: Fetch) -> tuple[Payload, ...]:
        if product not in self.products:
            raise DataFormatError(f"Unsupported SET product: {product.product_id}")
        return (fetch(f"{self.endpoint}/{product.product_id}", {}, "data"),)

    def parse(
        self, product: Product, window: TimeWindow, payloads: tuple[Payload, ...]
    ) -> tuple[Observation, ...]:
        if product not in self.products:
            raise DataFormatError(f"Unsupported SET product: {product.product_id}")
        try:
            lines = payloads[0].body.decode("ascii").splitlines()
        except UnicodeError as error:
            raise DataFormatError(f"SET {product.product_id} is not ASCII") from error
        observations: list[Observation] = []
        data_lines = 0
        release = None
        for number, line in enumerate(lines, start=1):
            parts = line.split()
            if not parts or parts[0].startswith("#"):
                match = re.match(r"# F10, S10, M10, Y10 data release ([0-9_]+)", line)
                if match:
                    release = match[1]
                continue
            try:
                if product == _SOLFSMY:
                    observations.extend(_solar(parts, window, release))
                else:
                    observations.extend(_dtc(parts, window))
                data_lines += 1
            except (TypeError, ValueError, InvalidOperation, OverflowError) as error:
                raise DataFormatError(f"SET {product.product_id} line {number}: {error}") from error
        if not data_lines:
            raise DataFormatError(f"SET {product.product_id} has no data lines")
        return tuple(observations)
