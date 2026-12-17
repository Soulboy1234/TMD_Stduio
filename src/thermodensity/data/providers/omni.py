"""NASA SPDF CDAWeb HAPI OMNI products at their native sample cadences."""

import logging
from datetime import timedelta
from math import nan

from thermodensity.core.exceptions import DownloadError
from thermodensity.core.operation import report_operation
from thermodensity.data.providers.base import ArchiveRequest, Fetch, Payload
from thermodensity.data.providers.hapi import Column, HapiProduct, HapiProvider
from thermodensity.data.providers.omni_cloud import month_url, parse_month
from thermodensity.data.providers.omni_daily import (
    DAILY_ENDPOINT,
    DAILY_PRODUCT,
    download_daily,
    parse_daily,
)
from thermodensity.data.providers.omni_high_res import download_high_res, parse_high_res
from thermodensity.data.providers.omni_web import WebColumn, WebListing
from thermodensity.data.providers.spdf import DAILY_ARCHIVE, download_daily_archive
from thermodensity.data.types import Observation, Product, TimeWindow

logger = logging.getLogger(__name__)

ENDPOINT = "https://cdaweb.gsfc.nasa.gov/hapi"


def decode_omni_kp(value: float) -> float:
    if not 0 <= value <= 90 or value != int(value) or value % 10 not in (0, 3, 7):
        return nan
    return round(value * 3 / 10) / 3


def _field(upstream: str, unit: str) -> Column:
    return Column(upstream, (unit,))


def _magnetic(suffix: str) -> dict[str, Column]:
    return {
        "bx_gse": _field(f"BX_GSE{suffix}", "nT"),
        "by_gse": _field(f"BY_GSE{suffix}", "nT"),
        "bz_gse": _field(f"BZ_GSE{suffix}", "nT"),
        "bx_gsm": Column(
            f"BX_GSE{suffix}", ("nT",), conversion="GSE/GSM shared X axis", derived=True
        ),
        "by_gsm": _field(f"BY_GSM{suffix}", "nT"),
        "bz_gsm": _field(f"BZ_GSM{suffix}", "nT"),
    }


_HOURLY = {
    **_magnetic("1800"),
    "sw_speed": _field("V1800", "Km/s"),
    "proton_density": _field("N1800", "Per cc"),
    "proton_temperature": _field("T1800", "Deg K"),
    "flow_pressure": _field("Pressure1800", "nPa"),
    "AE": _field("AE1800", "nT"),
    "Dst": _field("DST1800", "nT"),
    "Kp": Column("KP1800", ("",), decode_omni_kp, "OMNI x10 encoding to Kp thirds"),
    "ap": Column("AP_INDEX1800", ("nT",), conversion="published ap amplitude, unchanged"),
    "F10.7": _field("F10_INDEX1800", ""),
}

# NASA OMNI2 hourly data, spase://NASA/NumericalData/OMNI/PT1H.
# Variable IDs follow form/dx1.html, units and missing values follow html/ow_data.html.
_WEB_HOURLY = WebListing(
    "omni2",
    "hour",
    {
        "bx_gse": WebColumn(12, "BX, nT (GSE, GSM)", "nT", "999.9"),
        "bx_gsm": WebColumn(12, "BX, nT (GSE, GSM)", "nT", "999.9"),
        "by_gse": WebColumn(13, "BY, nT (GSE)", "nT", "999.9"),
        "bz_gse": WebColumn(14, "BZ, nT (GSE)", "nT", "999.9"),
        "by_gsm": WebColumn(15, "BY, nT (GSM)", "nT", "999.9"),
        "bz_gsm": WebColumn(16, "BZ, nT (GSM)", "nT", "999.9"),
        "proton_temperature": WebColumn(22, "SW Plasma Temperature, K", "K", "9999999"),
        "proton_density": WebColumn(23, "SW Proton Density, N/cm^3", "N/cm^3", "999.9"),
        "sw_speed": WebColumn(24, "SW Plasma Speed, km/s", "km/s", "9999"),
        "flow_pressure": WebColumn(28, "Flow pressure", "nPa", "99.99"),
        "Kp": WebColumn(38, "Kp index", "Kp*10", "99", decode_omni_kp),
        "Dst": WebColumn(40, "Dst-index, nT", "nT", "99999"),
        "AE": WebColumn(41, "AE-index, nT", "nT", "9999"),
        "ap": WebColumn(49, "ap_index, nT", "nT", "999"),
        "F10.7": WebColumn(50, "f10.7_index", "sfu", "999.9"),
    },
)

_HIGH_RES = {
    **_magnetic(""),
    "sw_speed": _field("flow_speed", "km/s"),
    "vx_gse": _field("Vx", "km/s"),
    "vy_gse": _field("Vy", "km/s"),
    "vz_gse": _field("Vz", "km/s"),
    "proton_density": _field("proton_density", "n/cc"),
    "proton_temperature": _field("T", "K"),
    "flow_pressure": _field("Pressure", "nPa"),
    "AE": _field("AE_INDEX", "nT"),
    "SYM-H": _field("SYM_H", "nT"),
}


class OmniProvider(HapiProvider):
    def __init__(self, endpoint: str = ENDPOINT, daily_endpoint: str = DAILY_ENDPOINT) -> None:
        self.daily_endpoint = daily_endpoint
        self._prefer_web = False
        super().__init__(
            endpoint,
            (
                HapiProduct(
                    Product("omni", "OMNI2_H0_MRG1HR", 3600, tuple(_HOURLY), timedelta(days=31)),
                    _HOURLY,
                    time_offset=timedelta(minutes=30),
                    request_at_bin_start=True,
                ),
                HapiProduct(
                    Product(
                        "omni",
                        "OMNI_HRO_1MIN",
                        60,
                        tuple(_HIGH_RES),
                        timedelta(days=3),
                        monthly_archive=True,
                    ),
                    _HIGH_RES,
                ),
                HapiProduct(
                    Product(
                        "omni",
                        "OMNI_HRO_5MIN",
                        300,
                        tuple(_HIGH_RES),
                        timedelta(days=14),
                        monthly_archive=True,
                    ),
                    _HIGH_RES,
                ),
            ),
        )

    @property
    def products(self) -> tuple[Product, ...]:
        return (*super().products, DAILY_PRODUCT)

    def archive_request(self, product: Product, window: TimeWindow) -> ArchiveRequest | None:
        if self.endpoint != ENDPOINT or self.daily_endpoint != DAILY_ENDPOINT:
            return None
        if product == DAILY_PRODUCT:
            return ArchiveRequest(DAILY_ARCHIVE, download_daily_archive)
        if product.monthly_archive:
            return ArchiveRequest(month_url(product, window))
        return None

    def download(self, product: Product, window: TimeWindow, fetch: Fetch) -> tuple[Payload, ...]:
        if product == DAILY_PRODUCT:
            return download_daily(window, fetch, self.daily_endpoint)
        if not self._prefer_web:
            try:
                return super().download(product, window, fetch)
            except DownloadError as error:
                if self.endpoint != ENDPOINT or not error.endpoint_unavailable:
                    raise
                message = "CDAWeb 连接失败，改用 NASA OMNIWeb 同一产品，保持原分辨率与缺测标记"
                logger.warning("%s: %s", message, error)
                report_operation(message)
        try:
            if product.product_id == "OMNI2_H0_MRG1HR":
                payloads = _WEB_HOURLY.download(product, window, fetch, self.daily_endpoint)
            else:
                payloads = download_high_res(product, window, fetch, self.daily_endpoint)
        except DownloadError as error:
            if error.endpoint_unavailable:
                # Both routes may be intermittent. Retry the primary on the next attempt.
                self._prefer_web = False
            raise
        self._prefer_web = True
        return payloads

    def parse(
        self, product: Product, window: TimeWindow, payloads: tuple[Payload, ...]
    ) -> tuple[Observation, ...]:
        if product == DAILY_PRODUCT:
            return parse_daily(payloads[0], window)
        if len(payloads) == 1 and payloads[0].role == "data":
            if product.product_id == "OMNI2_H0_MRG1HR":
                return _WEB_HOURLY.parse(payloads[0], product, window)
            if payloads[0].url == month_url(product, window):
                return parse_month(payloads[0], product, window, _HIGH_RES)
            return parse_high_res(payloads[0], product, window)
        return super().parse(product, window, payloads)
