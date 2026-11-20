"""Validate HAPI metadata and parse explicitly requested scalar CSV fields."""

import csv
import io
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from thermodensity.core.exceptions import DataFormatError
from thermodensity.data.providers.base import Fetch, Payload, json_object
from thermodensity.data.quality import normalize
from thermodensity.data.types import (
    EPOCH,
    Observation,
    ProcessingLevel,
    Product,
    Quality,
    TimeWindow,
    parse_utc,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Column:
    upstream: str
    units: tuple[str, ...]
    transform: Callable[[float], float] = float
    conversion: str = "identity"
    derived: bool = False


@dataclass(frozen=True)
class HapiProduct:
    product: Product
    columns: Mapping[str, Column]
    time_offset: timedelta = timedelta()
    version_column: str | None = None
    request_at_bin_start: bool = False


def _iso(time: datetime) -> str:
    return time.isoformat().replace("+00:00", "Z")


def _metadata(payload: Payload, spec: HapiProduct) -> dict[str, Any]:
    info = json_object(payload)
    try:
        if info["status"]["code"] != 1200:
            raise ValueError
        params = info["parameters"]
        columns = {p["name"]: p for p in params}
        if (
            len(columns) != len(params)
            or params[0]["name"] != "Time"
            or params[0]["type"] != "isotime"
        ):
            raise ValueError
        if spec.version_column is not None and spec.version_column in columns:
            version = columns[spec.version_column]
            if version.get("type") != "integer" or "size" in version:
                raise ValueError
        return info
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise DataFormatError(f"Invalid HAPI info for {spec.product.product_id}") from error


def _active_columns(
    info: dict[str, Any], spec: HapiProduct
) -> list[tuple[str, Column, str, tuple[Decimal, ...]]]:
    upstream = {p["name"]: p for p in info["parameters"]}
    active: list[tuple[str, Column, str, tuple[Decimal, ...]]] = []
    for parameter, binding in spec.columns.items():
        if binding.upstream not in upstream:
            logger.warning(
                "%s lacks the upstream field %s", spec.product.product_id, binding.upstream
            )
            continue
        field = upstream[binding.upstream]
        unit = field.get("units")
        raw_unit = "" if unit is None else str(unit)
        if (
            raw_unit.strip() not in binding.units
            or field.get("type") not in ("integer", "double")
            or "size" in field
            or "fill" not in field
        ):
            raise DataFormatError(f"Unexpected HAPI units, type or fill for {binding.upstream}")
        try:
            fill = () if field["fill"] is None else (Decimal(str(field["fill"])),)
        except InvalidOperation as error:
            raise DataFormatError(f"Invalid HAPI fill for {binding.upstream}") from error
        active.append((parameter, binding, raw_unit, fill))
    if not active:
        raise DataFormatError(f"No recognized fields in HAPI info for {spec.product.product_id}")
    return active


def _request_fields(
    info: dict[str, Any],
    spec: HapiProduct,
    active: list[tuple[str, Column, str, tuple[Decimal, ...]]],
) -> list[str]:
    requested = {column.upstream for _, column, _, _ in active}
    version_column = _version_column(info, spec)
    if version_column is not None:
        requested.add(version_column)
    # HAPI 2 servers can require the original metadata order.
    return [parameter["name"] for parameter in info["parameters"] if parameter["name"] in requested]


def _version_column(info: dict[str, Any], spec: HapiProduct) -> str | None:
    if spec.version_column is None:
        return None
    if any(p["name"] == spec.version_column for p in info["parameters"]):
        return spec.version_column
    logger.warning("%s omitted the upstream version field", spec.product.product_id)
    return None


def _version_level(version: str | None) -> ProcessingLevel:
    if version is None or not version.strip():
        return ProcessingLevel.UNKNOWN
    try:
        code = int(version)
        if code < 0:
            raise ValueError
    except ValueError as error:
        raise DataFormatError(f"Invalid HAPI version code: {version!r}") from error
    return {
        0: ProcessingLevel.QUICKLOOK,
        1: ProcessingLevel.PROVISIONAL,
        2: ProcessingLevel.DEFINITIVE,
    }.get(code // 10, ProcessingLevel.UNKNOWN)


class HapiProvider:
    def __init__(self, endpoint: str, specs: tuple[HapiProduct, ...]) -> None:
        self.endpoint = endpoint.rstrip("/")
        self._specs = {spec.product: spec for spec in specs}

    @property
    def products(self) -> tuple[Product, ...]:
        return tuple(self._specs)

    def download(self, product: Product, window: TimeWindow, fetch: Fetch) -> tuple[Payload, ...]:
        spec = self._specs[product]
        raw_info = fetch(f"{self.endpoint}/info", {"id": product.product_id}, "info")
        info = _metadata(raw_info, spec)
        fields = _request_fields(info, spec, _active_columns(info, spec))
        # The NASA hourly endpoint expects whole-hour request boundaries
        # even though it returns records tagged at half past the hour.
        request_offset = timedelta() if spec.request_at_bin_start else spec.time_offset
        try:
            start = max(window.start + request_offset, parse_utc(info["startDate"]))
            # Some implementations publish the last sample itself as stopDate.
            stop = min(window.end + request_offset, parse_utc(info["stopDate"]) + product.step)
        except (KeyError, TypeError, ValueError) as error:
            raise DataFormatError(f"Invalid HAPI availability for {product.product_id}") from error
        if start >= stop:
            return (raw_info,)
        result = fetch(
            f"{self.endpoint}/data",
            {
                "id": product.product_id,
                "parameters": ",".join(fields),
                "time.min": _iso(start),
                "time.max": _iso(stop),
                "format": "csv",
            },
            "data",
        )
        return raw_info, result

    def parse(
        self, product: Product, window: TimeWindow, payloads: tuple[Payload, ...]
    ) -> tuple[Observation, ...]:
        spec = self._specs[product]
        info = _metadata(payloads[0], spec)
        active = _active_columns(info, spec)
        if len(payloads) == 1:
            return ()
        payload = payloads[1]
        if payload.body.lstrip().startswith(b"{"):
            status = json_object(payload).get("status")
            if isinstance(status, dict) and status.get("code") == 1201:
                return ()
            raise DataFormatError(
                f"HAPI returned a non-CSV response for {product.product_id}: {status}"
            )
        fields = _request_fields(info, spec, active)
        version_column = spec.version_column
        observations = []
        try:
            csv_rows = csv.reader(io.StringIO(payload.body.decode("utf-8-sig")), strict=True)
            for row in csv_rows:
                if not row:
                    continue
                if len(row) != 1 + len(fields):
                    raise ValueError(f"expected {1 + len(fields)} columns, got {len(row)}")
                raw_time = row[0]
                time = parse_utc(raw_time) - spec.time_offset
                if (time - EPOCH) % product.step or not window.contains(time):
                    raise ValueError(f"off-cadence or out-of-window timestamp {raw_time}")
                values = dict(zip(fields, row[1:], strict=True))
                version = values.get(version_column) if version_column is not None else None
                level = _version_level(version)
                for name, binding, raw_unit, fill in active:
                    observation = normalize(
                        time,
                        name,
                        values[binding.upstream],
                        raw_unit,
                        fill=fill,
                        conversion=binding.conversion,
                        transform=binding.transform,
                        level=level,
                        version=version,
                        raw_time=raw_time,
                    )
                    if binding.derived and observation.quality_flag == Quality.VALID:
                        observation = replace(observation, quality_flag=Quality.DERIVED)
                    observations.append(observation)
        except (UnicodeError, csv.Error, ValueError) as error:
            raise DataFormatError(f"Invalid HAPI CSV for {product.product_id}: {error}") from error
        return tuple(observations)
