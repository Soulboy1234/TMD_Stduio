"""GFZ Potsdam range-based index web service."""

import logging
from datetime import timedelta
from decimal import Decimal

from thermodensity.core.exceptions import DataFormatError
from thermodensity.data.providers.base import Fetch, Payload, json_object
from thermodensity.data.quality import normalize
from thermodensity.data.types import (
    EPOCH,
    Observation,
    ProcessingLevel,
    Product,
    TimeWindow,
    parse_utc,
)

ENDPOINT = "https://kp.gfz.de/app/json/"
logger = logging.getLogger(__name__)
_LEVELS = {
    "def": ProcessingLevel.DEFINITIVE,
    "pre": ProcessingLevel.PROVISIONAL,
    "nowcast": ProcessingLevel.PROVISIONAL,
}
_PRODUCTS = tuple(
    Product("gfz", upstream, cadence, (name,), timedelta(days=31))
    for upstream, cadence, name in (
        ("Kp", 10800, "Kp"),
        ("ap", 10800, "ap"),
        ("Ap", 86400, "Ap"),
        ("Fobs", 86400, "F10.7"),
        ("Fadj", 86400, "F10.7"),
    )
)


class GfzProvider:
    def __init__(self, endpoint: str = ENDPOINT) -> None:
        self.endpoint = endpoint

    @property
    def products(self) -> tuple[Product, ...]:
        return _PRODUCTS

    def download(self, product: Product, window: TimeWindow, fetch: Fetch) -> tuple[Payload, ...]:
        # GFZ accepts whole seconds and treats the end as inclusive.
        params = {
            "index": product.product_id,
            "start": window.start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end": (window.end - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        return (fetch(self.endpoint, params, "data"),)

    def parse(
        self, product: Product, window: TimeWindow, payloads: tuple[Payload, ...]
    ) -> tuple[Observation, ...]:
        payload = json_object(payloads[0])
        times = payload.get("datetime")
        values = payload.get(product.product_id)
        if not isinstance(times, list) or not isinstance(values, list) or len(times) != len(values):
            raise DataFormatError(f"GFZ array lengths or fields invalid for {product.product_id}")
        status = payload.get("status", payload.get(f"{product.product_id}status"))
        if status is None or status == []:
            if product.product_id in ("Kp", "ap", "Ap"):
                logger.warning("GFZ omitted processing status for %s", product.product_id)
            status = [None] * len(times)
        if not isinstance(status, list) or len(status) != len(times):
            raise DataFormatError(f"GFZ status array length invalid for {product.product_id}")
        name = product.parameters[0]
        observations = []
        for raw_time, value, version in zip(times, values, status, strict=True):
            if not isinstance(raw_time, str) or (
                version is not None and not isinstance(version, str)
            ):
                raise DataFormatError(f"Invalid GFZ timestamp or status for {product.product_id}")
            try:
                time = parse_utc(raw_time if len(raw_time) != 10 else f"{raw_time}T00:00:00Z")
                if (time - EPOCH) % product.step or not window.contains(time):
                    raise ValueError("off-cadence or out-of-window timestamp")
            except ValueError as error:
                raise DataFormatError(f"Invalid GFZ sample time {raw_time}: {error}") from error
            observations.append(
                normalize(
                    time,
                    name,
                    None if value is None else str(value),
                    "sfu" if name == "F10.7" else "index",
                    fill=(Decimal(-1),),
                    level=_LEVELS.get(version or "", ProcessingLevel.UNKNOWN),
                    version=version,
                    raw_time=raw_time,
                )
            )
        return tuple(observations)
