"""Stable serialization and numeric identity for model results."""

import json
from datetime import datetime
from hashlib import sha256
from typing import Any
from uuid import UUID

import numpy as np

from thermodensity.core.schemas import DensityField, Output


def encode_json(value: Any) -> str:
    def convert(item: Any) -> str:
        if isinstance(item, datetime):
            return item.isoformat()
        if isinstance(item, UUID):
            return str(item)
        raise TypeError(f"Cannot serialize {type(item).__name__}")

    return json.dumps(value, default=convert, sort_keys=True, allow_nan=False)


def field_outputs(field: DensityField) -> dict[str, Output]:
    outputs = {"density": field.density_kg_m3, **field.species_number_density}
    if field.temperature_k is not None:
        outputs["temperature"] = field.temperature_k
    if field.exospheric_temperature_k is not None:
        outputs["exospheric_temperature"] = field.exospheric_temperature_k
    if field.density_std_kg_m3 is not None:
        outputs["density_std"] = field.density_std_kg_m3
    return outputs


def result_hash(field: DensityField) -> str:
    """Hash variable names, shape, and little-endian float64 values in C order."""
    digest = sha256()
    for name, output in sorted(field_outputs(field).items()):
        digest.update(encode_json([name, field.request.shape]).encode())
        digest.update(np.asarray(output, dtype="<f8").tobytes())
    return digest.hexdigest()
