"""Read the shared CLI and desktop manual driver document."""

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

from thermodensity.core.schemas import SourceRecord
from thermodensity.models.drivers.manual import ManualValue


def load_manual_drivers(path: Path) -> dict[str, dict[str, ManualValue]]:
    path = path.expanduser().resolve()
    content = path.read_bytes()
    source = SourceRecord(
        "user", "manual-json", source_file=str(path), file_hash=sha256(content).hexdigest()
    )
    data = json.loads(content)
    if not isinstance(data, dict):
        raise ValueError("驱动 JSON 顶层必须按模型 ID 分组")
    drivers = {}
    for model, inputs in data.items():
        if not isinstance(inputs, dict):
            raise ValueError(f"{model} 的驱动必须是参数对象")
        result = {}
        for name, entry in inputs.items():
            if not isinstance(entry, dict) or not {"values", "unit", "time_tags"} <= entry.keys():
                raise ValueError(f"{model}/{name} 必须包含 values、unit、time_tags")
            if not isinstance(entry["unit"], str):
                raise ValueError(f"{model}/{name} 的 unit 必须是字符串")
            origin = source
            if model == "tmd_resnet" and "hypothetical" in entry:
                if not isinstance(entry["hypothetical"], bool):
                    raise ValueError(f"{model}/{name} hypothetical 必须为布尔值")
                if entry["hypothetical"]:
                    origin = replace(source, product_id="hypothetical")
            result[name] = ManualValue(entry["values"], entry["unit"], entry["time_tags"], origin)
        drivers[model] = result
    return drivers
