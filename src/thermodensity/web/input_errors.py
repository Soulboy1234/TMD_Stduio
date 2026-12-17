"""Browser input messages. Keep parser diagnostics separate from the display text."""

from collections.abc import Mapping
from datetime import datetime

from pydantic import ValidationError

from thermodensity.data.types import TimeWindow, parse_utc

_TIME_FORMAT = "请填写带时区的有效时间，例如 2025-01-01T00:00:00Z"
_PRECISION = "时间精度不能高于微秒"
_ORDER = "开始时间必须早于结束时间"


# The orbit engine also serves non-browser clients. Translate its known, exact
# reasons at this boundary without classifying arbitrary text from an import.
_ORBIT_TIME_MESSAGES = {
    "end: must follow epoch": f"轨道 UTC 区间无效，{_ORDER}",
    "environment: valid_end must follow valid_start": f"环境 UTC 区间无效，{_ORDER}",
    "time window crosses a leap second unsupported by model datetime inputs": (
        "轨道 UTC 区间不支持跨越闰秒"
    ),
    "environment: requested UTC window is not covered; extrapolation refused": (
        "环境有效期未覆盖轨道 UTC 区间，请检查起止时间。系统不会外推。"
    ),
    "duration: invalid value or unit": "请填写大于零的轨道时长并选择有效单位",
    "duration: require a finite value": "轨道时长必须是有限数值",
    "duration: calendar months must be positive integers": "以月为单位时，轨道时长必须是正整数",
    "output: maximum 180 days and 300001 output points": (
        "轨道时长不能超过 180 天，输出点数不能超过 300,001"
    ),
}


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400, *, diagnostic: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.diagnostic = diagnostic

    def payload(self) -> dict[str, str]:
        result = {"error": str(self)}
        if self.diagnostic:
            result["diagnostic"] = self.diagnostic
        return result


def utc_input(value: object, label: str = "UTC 时刻无效") -> datetime:
    try:
        return parse_utc(str(value))
    except ValueError as error:
        hint = _PRECISION if "microsecond" in str(error) else _TIME_FORMAT
        raise ApiError(f"{label}，{hint}", diagnostic=str(error)) from error


def utc_window(payload: Mapping[str, object]) -> TimeWindow:
    """Only browse and sync use half-open intervals. Density axes include their end."""
    start = utc_input(payload.get("start", ""), "UTC 区间无效，请检查开始时间")
    end = utc_input(payload.get("end", ""), "UTC 区间无效，请检查结束时间")
    try:
        return TimeWindow(start, end)
    except ValueError as error:
        raise ApiError(f"UTC 区间无效，{_ORDER}", diagnostic=str(error)) from error


def orbit_time_error(error: Exception) -> ApiError | None:
    """Handle the orbit parser directly and when wrapped by a request validator."""
    field = "epoch"
    if isinstance(error, ValidationError):
        # Use the field and underlying cause, never the supplied request or a traceback.
        details = error.errors(include_input=False, include_url=False)
        if not details:
            return None
        first = details[0]
        if first["loc"]:
            field = str(first["loc"][-1])
        detail = str(first.get("ctx", {}).get("error", ""))
    else:
        detail = str(error)
    message = _ORBIT_TIME_MESSAGES.get(detail)
    if detail.startswith("epoch: ERFA leap-second table does not cover"):
        message = "轨道 UTC 时刻超出闰秒表支持范围，请检查日期"
    elif detail.startswith(
        ("epoch: require ISO 8601", "epoch: timezone", "UTC: maximum precision")
    ):
        name = {
            "epoch": "初始历元",
            "end": "结束时间",
            "valid_start": "环境开始时间",
            "valid_end": "环境结束时间",
            "issued_at": "签发时间",
        }.get(field, "时间")
        hint = _PRECISION if "microsecond" in detail else _TIME_FORMAT
        message = f"轨道 UTC {name}无效，{hint}"
    return ApiError(message, diagnostic=detail) if message else None
