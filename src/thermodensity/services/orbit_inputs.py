"""Bounded content imports. No client-supplied filesystem paths are opened."""

import csv
import io
from hashlib import sha256
from typing import Any

from thermodensity.models.base import ModelMetadata
from thermodensity.models.tmd_resnet.features import HISTORY_NAMES
from thermodensity.models.tmd_resnet.screening import check_manual_fill
from thermodensity.orbit.schemas import Parameter
from thermodensity.orbit.spacecraft import UNITS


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


def environment_columns(metadata: ModelMetadata) -> dict[str, tuple[str, int, str]]:
    return {
        f"{r.name}{f'[{i}]' if r.width > 1 else ''} ({r.unit})": (r.name, i, r.unit)
        for r in (*metadata.required_drivers, *metadata.optional_drivers)
        for i in range(r.width)
    }


def environment_template(metadata: ModelMetadata, start: str, end: str) -> str:
    """Deliberately incomplete example: placeholders cannot be run as observations."""
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    columns = environment_columns(metadata)
    writer.writerow(["time_utc", *columns])
    for stamp in (start, end):
        writer.writerow([stamp, *("REPLACE_WITH_VALUE" for _ in columns)])
    return stream.getvalue()


def import_environment_csv(
    content: bytes, metadata: ModelMetadata, interpolation: str, source: str
) -> list[tuple[str, list[dict[str, Any]]]]:
    if interpolation == "tmd_minute_linear" and metadata.model_id != "tmd_resnet":
        raise ValueError("environment CSV: tmd_minute_linear requires TMD")
    if len(content) > 2 * 1024 * 1024:
        raise ValueError("environment CSV: maximum 2 MiB")
    try:
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    except UnicodeDecodeError as error:
        raise ValueError("environment CSV: require UTF-8 encoding") from error
    columns = environment_columns(metadata)
    headings = reader.fieldnames or []
    if (
        not headings
        or headings[0] != "time_utc"
        or len(set(headings)) != len(headings)
        or set(headings[1:]) - columns.keys()
    ):
        raise ValueError("environment CSV: use the selected model's template and units")
    requirements = {r.name: r for r in (*metadata.required_drivers, *metadata.optional_drivers)}
    names = {columns[h][0] for h in headings[1:]}
    if not {r.name for r in metadata.required_drivers} <= names:
        raise ValueError("environment CSV: missing required drivers")
    if any(
        sum(columns[h][0] == name for h in headings[1:]) != requirements[name].width
        for name in names
    ):
        raise ValueError("environment CSV: provide every vector component")
    samples: dict[str, list[list[Any]]] = {h: [] for h in headings[1:]}
    for line, row in enumerate(reader, start=2):
        if line > 300002 or None in row or any(v is None or not v.strip() for v in row.values()):
            raise ValueError(f"environment CSV row {line}: missing/extra fields or row limit")
        for heading, series in samples.items():
            try:
                value = float(row[heading])
            except ValueError as error:
                raise ValueError(
                    f"environment CSV row {line}, {heading}: require a number"
                ) from error
            requirement = requirements[columns[heading][0]]
            if not requirement.minimum <= value <= requirement.maximum:
                raise ValueError(f"environment CSV row {line}, {heading}: outside model range")
            if metadata.model_id == "tmd_resnet":
                check_manual_fill(requirement.name, value)
            if requirement.name == "dTc" and (value != int(value) or interpolation != "step"):
                raise ValueError("environment CSV: Manual dTc requires integer K and step sampling")
            series.append([row["time_utc"], value])
    digest = sha256(content).hexdigest()
    return [
        (
            name,
            [
                Parameter.model_validate(
                    {
                        "mode": "series",
                        "unit": requirement.unit,
                        "source": source,
                        "file_sha256": digest,
                        "interpolation": (
                            ("linear" if name in HISTORY_NAMES else "step")
                            if interpolation == "tmd_minute_linear"
                            else interpolation
                        ),
                        "samples": samples[heading],
                    }
                ).model_dump(mode="json")
                for heading, (field, _, _) in columns.items()
                if field == name
            ],
        )
        for name, requirement in requirements.items()
        if name in names
    ]
