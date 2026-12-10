"""Editable presentation names, separate from immutable scientific inputs."""

import re
import unicodedata
from typing import Any

from thermodensity.orbit.time_system import utc

STATUS_LABELS = {
    "completed": "已完成",
    "cancelled": "未完成-已取消",
    "stopped": "未完成-已停止",
    "failed": "未完成-失败",
}


def simulation_name(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("模拟名称必须是文本")
    name = value.strip()
    if not name or len(name) > 200 or any(unicodedata.category(c).startswith("C") for c in name):
        raise ValueError("模拟名称须为 1–200 个字符，不能包含控制字符")
    return name


def safe_part(value: str, budget: int = 64) -> str:
    value = re.sub(r'[<>:"/\\|?*\s]+', "_", value).strip(". _") or "Run"
    return value.encode("utf-8")[:budget].decode("utf-8", errors="ignore").rstrip(". _")


def storage_name(manifest: dict[str, Any]) -> str:
    def stamp(key: str) -> str:
        return (
            utc(manifest[key]).strftime("%Y%m%dT%H%M%S")
            + (f"{utc(manifest[key]).microsecond:06d}" if utc(manifest[key]).microsecond else "")
            + "Z"
        )

    model = manifest.get("model_name") or manifest["model"]
    return "_".join(
        [
            safe_part(manifest["name"]),
            stamp("epoch"),
            stamp("actual_end"),
            safe_part(model, 28),
            STATUS_LABELS.get(manifest["status"], "未完成"),
        ]
    )
