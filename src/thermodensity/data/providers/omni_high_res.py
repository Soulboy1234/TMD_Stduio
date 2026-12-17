"""Official OMNIWeb HRO listing transport for the same 1/5 minute OMNI products.

Schema: https://omniweb.gsfc.nasa.gov/form/omni_min.html and html/HROdocum.html.
This changes transport only; fill tokens remain missing, and no time averaging occurs.
"""

from thermodensity.data.providers.base import Fetch, Payload
from thermodensity.data.providers.omni_web import WebColumn, WebListing
from thermodensity.data.types import Observation, Product, TimeWindow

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

_LISTINGS = {
    "OMNI_HRO_1MIN": WebListing("omni_min", "min", COLUMNS),
    "OMNI_HRO_5MIN": WebListing("omni_5min", "5min", COLUMNS),
}


def download_high_res(
    product: Product, window: TimeWindow, fetch: Fetch, endpoint: str
) -> tuple[Payload, ...]:
    if product.product_id not in _LISTINGS:
        raise ValueError("OMNIWeb HRO transport requires an unchanged 1/5-minute product")
    return _LISTINGS[product.product_id].download(product, window, fetch, endpoint)


def parse_high_res(
    payload: Payload, product: Product, window: TimeWindow
) -> tuple[Observation, ...]:
    return _LISTINGS[product.product_id].parse(payload, product, window)
