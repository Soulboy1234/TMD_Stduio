"""Declared synthetic initial orbits and J2 secular sun-synchronous inclination."""

from math import acos, degrees, isfinite, pi, sqrt

from thermodensity.orbit.constants import DAY_SECONDS, EARTH_RADIUS_M, J2, MU

TROPICAL_YEAR_DAYS = 365.2422
PRESETS = {
    "circular": "400 km 低倾角近圆轨道",
    "polar": "400 km 近极轨轨道",
    "sso": "400 km 太阳同步轨道",
}


def height_elements(
    height_km: float, eccentricity: float, *, sun_sync: bool = False
) -> dict[str, float]:
    if not isfinite(height_km) or not 0 < height_km <= 100000:
        raise ValueError("平均参考高度须为 0–100000 km 之间的正数")
    if not 0 <= eccentricity < 1:
        raise ValueError("偏心率须满足 0≤e<1")
    a = EARTH_RADIUS_M + height_km * 1000
    if a * (1 - eccentricity) <= EARTH_RADIUS_M:
        raise ValueError("该高度与偏心率组合使近地点低于参考地表")
    result = {
        "a_km": a / 1000,
        "mean_reference_height_km": height_km,
        "perigee_reference_height_km": (a * (1 - eccentricity) - EARTH_RADIUS_M) / 1000,
        "apogee_reference_height_km": (a * (1 + eccentricity) - EARTH_RADIUS_M) / 1000,
        "period_s": 2 * pi * sqrt(a**3 / MU),
    }
    if sun_sync:
        target = 2 * pi / (TROPICAL_YEAR_DAYS * DAY_SECONDS)
        coefficient = (
            1.5 * J2 * sqrt(MU / a**3) * (EARTH_RADIUS_M / a) ** 2 / (1 - eccentricity**2) ** 2
        )
        cosine = -target / coefficient
        if not -1 <= cosine <= 1:
            raise ValueError("该高度与偏心率无法满足 J2 一阶太阳同步条件")
        result["i_deg"] = degrees(acos(cosine))
        result["target_raan_rate_deg_day"] = 360 / TROPICAL_YEAR_DAYS
    return result


def preset(name: str, epoch: str) -> dict[str, object]:
    if name not in PRESETS:
        raise ValueError("未知轨道模板")
    info = height_elements(400, 0, sun_sync=name == "sso")
    return {
        "initial_state": {
            "mode": "elements",
            "epoch": epoch,
            "a_km": info["a_km"],
            "e": 0,
            "i_deg": info.get("i_deg", 89 if name == "polar" else 28.5),
            "raan_deg": 0,
            "argp_deg": 0,
            "nu_deg": 0,
        },
        "summary": info,
        "note": "合成初值；太阳同步为 J2 一阶平均节点进动近似，未指定地方时，非真实卫星星历。",
    }
