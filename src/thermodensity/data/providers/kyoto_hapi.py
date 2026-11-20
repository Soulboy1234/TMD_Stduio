"""Kyoto WDC Best Available geomagnetic products confirmed in HAPI catalog/info."""

from datetime import timedelta

from thermodensity.data.providers.hapi import Column, HapiProduct, HapiProvider
from thermodensity.data.types import Product

ENDPOINT = "https://wdc.kugi.kyoto-u.ac.jp/hapi"


def _spec(dataset: str, parameter: str, field: str, cadence: int) -> HapiProduct:
    return HapiProduct(
        Product(
            "kyoto", dataset, cadence, (parameter,), timedelta(days=31 if cadence == 3600 else 3)
        ),
        {parameter: Column(field, ("nT",))},
        time_offset=timedelta(minutes=29, seconds=30) if cadence == 3600 else timedelta(),
        version_column="versionCode",
    )


class KyotoHapiProvider(HapiProvider):
    def __init__(self, endpoint: str = ENDPOINT) -> None:
        super().__init__(
            endpoint,
            (
                _spec("hour_dst", "Dst", "dstValue", 3600),
                _spec("hour_ae", "AE", "aeValue", 3600),
                _spec("min_ae", "AE", "aeValue", 60),
                _spec("min_asysym", "SYM-H", "symHValue", 60),
            ),
        )
