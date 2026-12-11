"""Full-resolution downloads for grids, time series and sections, without model calls."""

import csv
import json
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import Any
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import pandas as pd

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.core.schemas import DensityField


def serializable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): serializable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [serializable(v) for v in value]
    if isinstance(value, np.ndarray):
        return serializable(value.tolist())
    if isinstance(value, np.generic):
        return serializable(value.item())
    if isinstance(value, float) and not np.isfinite(value):
        return None
    if isinstance(value, (datetime, Path, UUID)):
        return str(value)
    return value


class ResultArchiveService:
    def __init__(self, data_root: Path) -> None:
        self.root = data_root / "exports" / "results"

    def export(
        self,
        fields: Sequence[DensityField],
        records: Sequence[dict[str, Any]],
        cancelled: Event,
        *,
        extras: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not fields:
            raise ValueError("没有可下载的结果")
        self.root.mkdir(parents=True, exist_ok=True)
        export_id = str(uuid4())
        final = self.root / f"{export_id}.zip"
        partial = self.root / f".{export_id}.partial"
        try:
            with (
                TemporaryDirectory(prefix="result-download-") as temp,
                ZipFile(partial, "x", ZIP_DEFLATED) as archive,
            ):
                if extras:
                    archive.writestr(
                        "derived-and-drivers.json",
                        json.dumps(serializable(extras), ensure_ascii=False, allow_nan=False),
                    )
                for number, field in enumerate(fields):
                    if cancelled.is_set():
                        raise SimulationCancelled("结果下载已取消")
                    data = {
                        "time_utc": np.array(
                            [t.isoformat() for t in field.time_utc.ravel()]
                        ).reshape(field.request.shape),
                        "latitude_deg": field.latitude_deg,
                        "longitude_deg": field.longitude_deg,
                        "altitude_km": field.altitude_km,
                        "density_kg_m3": np.asarray(field.density_kg_m3),
                    }
                    if field.density_std_kg_m3 is not None:
                        data["density_std_kg_m3"] = np.asarray(field.density_std_kg_m3)
                    if field.temperature_k is not None:
                        data["temperature_k"] = np.asarray(field.temperature_k)
                    if field.exospheric_temperature_k is not None:
                        data["exospheric_temperature_k"] = np.asarray(
                            field.exospheric_temperature_k
                        )
                    for species, values in field.species_number_density.items():
                        data[f"{species}_number_density_m3"] = np.asarray(values)
                    prefix = f"result-{number + 1}"
                    npz = Path(temp) / f"{prefix}.npz"
                    np.savez_compressed(npz, allow_pickle=False, **data)
                    archive.write(npz, npz.name)
                    table = Path(temp) / f"{prefix}.csv"
                    arrays = [np.asarray(v).ravel() for v in data.values()]
                    with table.open("w", newline="", encoding="utf-8") as stream:
                        writer = csv.writer(stream)
                        writer.writerow(data)
                        for index in range(field.time_utc.size):
                            if index % 1024 == 0 and cancelled.is_set():
                                raise SimulationCancelled("结果下载已取消")
                            writer.writerow([column[index] for column in arrays])
                    archive.write(table, table.name)
                    archive.writestr(
                        f"{prefix}.json",
                        json.dumps(
                            serializable(
                                {
                                    "model": field.model_id,
                                    "run_id": field.run_id,
                                    "shape": field.request.shape,
                                    "units": {
                                        "time_utc": "UTC",
                                        "latitude_deg": "degree_north",
                                        "longitude_deg": "degree_east",
                                        "altitude_km": "km",
                                        "density_kg_m3": "kg m-3",
                                        "density_std_kg_m3": "kg m-3",
                                        "temperature_k": "K",
                                        "exospheric_temperature_k": "K",
                                        "species_number_density": "m-3",
                                    },
                                    "record": next(
                                        (
                                            r
                                            for r in records
                                            if str(r.get("run_id")) == str(field.run_id)
                                        ),
                                        {},
                                    ),
                                    "calculation_metadata": dict(field.calculation_metadata),
                                    "sampling": (
                                        "full original arrays in C order; no display decimation; "
                                        "NPZ retains original dimensions; "
                                        "missing numeric values are NaN"
                                    ),
                                }
                            ),
                            ensure_ascii=False,
                            allow_nan=False,
                        ),
                    )
            if cancelled.is_set():
                raise SimulationCancelled("结果下载已取消")
            partial.replace(final)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        return {"download_url": f"/api/results/download?id={export_id}", "count": len(fields)}

    def export_observations(self, records: pd.DataFrame, cancelled: Event) -> dict[str, Any]:
        if records.empty:
            raise ValueError("没有可下载的环境记录")
        self.root.mkdir(parents=True, exist_ok=True)
        export_id = str(uuid4())
        final = self.root / f"{export_id}.zip"
        partial = self.root / f".{export_id}.partial"
        try:
            with TemporaryDirectory(prefix="observation-download-") as temp:
                path = Path(temp) / "observations.csv"
                with path.open("w", encoding="utf-8", newline="") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(records.columns)
                    for index, row in enumerate(records.itertuples(index=False, name=None)):
                        if index % 1024 == 0 and cancelled.is_set():
                            raise SimulationCancelled("环境记录下载已取消")
                        writer.writerow(row)
                with ZipFile(partial, "x", ZIP_DEFLATED) as archive:
                    archive.write(path, path.name)
                    archive.writestr(
                        "README.txt",
                        (
                            "All queried original records; no table truncation or plot decimation. "
                            "UTC, units, quality and source columns are retained.\n"
                        ),
                    )
                if cancelled.is_set():
                    raise SimulationCancelled("环境记录下载已取消")
                partial.replace(final)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        return {"download_url": f"/api/results/download?id={export_id}", "count": len(records)}

    def download(self, export_id: str) -> Path:
        if str(UUID(export_id)) != export_id:
            raise ValueError("下载 ID 无效")
        target = self.root / f"{export_id}.zip"
        if not target.is_file() or target.is_symlink():
            raise ValueError("下载文件不存在")
        return target
