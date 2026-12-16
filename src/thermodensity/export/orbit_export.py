"""Full precision scientific exports with units, immutable sources and cancellation."""

import csv
import json
from pathlib import Path
from threading import Event
from typing import Any
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import h5netcdf
import numpy as np

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.orbit.ground_track import ground_track
from thermodensity.services.orbit_analysis import orbit_averages
from thermodensity.services.orbit_store import (
    POINT_LOSSES,
    TEXT_KEYS,
    VECTOR_KEYS,
    OrbitStore,
    point_losses,
    unit,
)
from thermodensity.visualization.orbit import draw_orbit


def export_orbit(store: OrbitStore, root: Path, run_id: str, cancelled: Event) -> dict[str, Any]:
    manifest = store.manifest(run_id)
    directory = store.directory(run_id)
    export_id = str(uuid4())
    destination = root / run_id
    destination.mkdir(parents=True, exist_ok=True)
    temporary = destination / f".{export_id}.partial.zip"
    final = destination / f"{manifest['storage_name']}__{export_id}.zip"
    # Sidecars carry units, reference frames, assumptions and unavailable field meanings.
    try:
        with ZipFile(temporary, "x", compression=ZIP_DEFLATED) as archive:
            for name in manifest["sha256"]:
                if cancelled.is_set():
                    raise SimulationCancelled("orbit export cancelled")
                archive.write(directory / name, name)
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
            if (directory / "display.json").is_file():
                archive.write(directory / "display.json", "display.json")
            with h5netcdf.File(directory / "trajectory.nc", "r") as data:
                count = int(data.attrs["valid_count"])
                keys = list(data.variables)
                # Keep immutable historical NC attributes intact when re-exporting.
                # Include both base variable names and every actual CSV heading.
                units = {
                    key: str(data.variables[key].attrs.get("units", unit(key))) for key in keys
                }
                units.update(
                    {
                        f"{key}_{axis}": units[key]
                        for key in keys
                        if key in VECTOR_KEYS
                        for axis in "xyz"
                    }
                )
                headings = [
                    f"{key}_{axis}" if key in VECTOR_KEYS else key
                    for key in keys
                    for axis in ("xyz" if key in VECTOR_KEYS else [""])
                ]
                initial_height = float(data.variables["altitude_m"][0])
                derived = [target for target, source in POINT_LOSSES.items() if source in keys]
                headings.extend(derived)
                units.update({key: unit(key) for key in derived})
                # Stream CSV through a temporary file; never load the full run into memory.
                csv_path = destination / f".{export_id}.csv"
                try:
                    with csv_path.open("x", encoding="utf-8", newline="") as stream:
                        writer = csv.writer(stream)
                        writer.writerow(headings)
                        for start in range(0, count, 1024):
                            if cancelled.is_set():
                                raise SimulationCancelled("orbit export cancelled")
                            block = {
                                key: variable[start : min(start + 1024, count)]
                                for key, variable in data.variables.items()
                            }
                            block.update(point_losses(block, initial_height))
                            for i in range(len(block["elapsed_s"])):
                                row: list[Any] = []
                                for key in block:
                                    value = block[key][i]
                                    if key in VECTOR_KEYS:
                                        row.extend(repr(float(x)) for x in value)
                                    elif key in TEXT_KEYS:
                                        row.append(
                                            value.decode() if isinstance(value, bytes) else value
                                        )
                                    else:
                                        row.append(repr(float(value)) if np.isfinite(value) else "")
                                writer.writerow(row)
                    archive.write(csv_path, "trajectory.csv")
                finally:
                    csv_path.unlink(missing_ok=True)
                archive.writestr(
                    "trajectory.csv.metadata.json",
                    json.dumps(
                        {
                            "units": units,
                            "time_utc": {
                                "format": "ISO 8601",
                                "scale": "UTC",
                                "precision": "microsecond",
                            },
                            "manifest": manifest,
                        },
                        ensure_ascii=False,
                    ),
                )
                if cancelled.is_set():
                    raise SimulationCancelled("orbit export cancelled")
                # Dense input boundaries can exceed the interactive display budget.
                preview = {
                    name: np.asarray(data.variables[name][:count])
                    for name in ("elapsed_s", "altitude_m", "longitude_deg", "latitude_deg")
                }
            period = manifest.get("diagnostics", {}).get("initial_period_s")
            track = ground_track(
                preview["longitude_deg"],
                preview["latitude_deg"],
                preview["elapsed_s"],
                max_gap_s=float(period) / 30 if period else None,
            )
            averages = orbit_averages(store, run_id, cancelled)
            archive.writestr(
                "orbit_averages.json", json.dumps(averages, ensure_ascii=False, allow_nan=False)
            )
            image = destination / f".{export_id}.png"
            try:
                draw_orbit(preview, image, track)
                archive.write(image, "orbit.png")
            finally:
                image.unlink(missing_ok=True)
        if cancelled.is_set():
            raise SimulationCancelled("orbit export cancelled")
        temporary.rename(final)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return {
        "run_id": run_id,
        "export_id": export_id,
        "download_name": final.name,
        "download_url": f"/api/orbit/download?run_id={run_id}&export_id={export_id}",
    }
