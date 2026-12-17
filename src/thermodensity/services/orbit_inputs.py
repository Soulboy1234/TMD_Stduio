"""Bounded content imports. No client-supplied filesystem paths are opened."""

import csv
import io
from hashlib import sha256
from typing import Any

from thermodensity.models.base import ModelMetadata
from thermodensity.orbit.schemas import Parameter
from thermodensity.orbit.spacecraft import UNITS
from thermodensity.services.manual_csv import parse_csv, template


def import_spacecraft_csv(content: str | bytes, interpolation: str) -> dict[str, Any]:
    raw = content.encode() if isinstance(content, str) else content
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("spacecraft CSV: maximum 2 MiB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError("spacecraft CSV: require UTF-8 encoding") from error
    reader = csv.DictReader(io.StringIO(text))
    headings = reader.fieldnames or []
    if (
        not headings
        or headings[0] != "time_utc"
        or len(set(headings)) != len(headings)
        or set(headings) - {"time_utc", *UNITS}
    ):
        raise ValueError("spacecraft CSV: expected time_utc and recognized physical field names")
    samples: dict[str, list[list[Any]]] = {key: [] for key in headings[1:]}
    if not samples:
        raise ValueError("spacecraft CSV: no parameter fields")
    for line, row in enumerate(reader, start=2):
        if line > 300002 or None in row or any(v is None or not v.strip() for v in row.values()):
            raise ValueError(
                f"spacecraft CSV row {line}: missing/extra fields or row limit exceeded"
            )
        for key in samples:
            try:
                samples[key].append([row["time_utc"], float(row[key])])
            except ValueError as error:
                raise ValueError(f"spacecraft CSV row {line}, field {key}: {error}") from error
    digest = sha256(raw).hexdigest()
    return {
        key: Parameter.model_validate(
            {
                "mode": "series",
                "unit": UNITS[key],
                "samples": rows,
                "interpolation": interpolation,
                "source": "user spacecraft CSV",
                "file_sha256": digest,
            }
        ).model_dump(mode="json")
        for key, rows in samples.items()
    }


def environment_template(metadata: ModelMetadata, start: str, end: str) -> str:
    return template(metadata, (start, end))


def import_environment_csv(
    content: bytes, metadata: ModelMetadata, interpolation: str, source: str
) -> list[tuple[str, list[dict[str, Any]]]]:
    if interpolation == "tmd_minute_linear" and metadata.model_id != "tmd_resnet":
        raise ValueError("environment CSV: tmd_minute_linear requires TMD")
    if len(content) > 2 * 1024 * 1024:
        raise ValueError("environment CSV: maximum 2 MiB")
    return parse_csv(content, metadata).orbit_drivers(interpolation, source)
