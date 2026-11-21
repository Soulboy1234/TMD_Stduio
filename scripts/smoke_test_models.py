"""Run the same point through two models and optionally time paired batch samples."""

import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Any

import numpy as np

from thermodensity.core.schemas import DensityField
from thermodensity.services.model_service import ModelService


def _point_summary(field: DensityField) -> dict[str, Any]:
    return {
        "run_id": field.run_id,
        "model_version": field.model_version,
        "package_version": field.calculation_metadata["package_version"],
        "density_kg_m3": float(field.density_kg_m3),
        "temperature_k": float(field.temperature_k) if field.temperature_k is not None else None,
        "driver_mode": field.driver_mode,
        "provider": field.calculation_metadata["provider_id"],
        "quality": sorted(
            {
                flag
                for driver in field.driver_metadata
                for source in driver.sources
                for flag in source.quality_flags
            }
        ),
        "provenance_status": field.provenance_status,
        "runtime_seconds": field.calculation_metadata["runtime_seconds"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path)
    parser.add_argument("--time", default="2025-01-01T12:00:00Z")
    parser.add_argument("--altitude", type=float, default=400)
    parser.add_argument("--latitude", type=float, default=53.5)
    parser.add_argument("--longitude", type=float, default=122.3)
    parser.add_argument("--nrlmsis-mode", choices=("automatic", "database"), default="automatic")
    parser.add_argument("--jb2008-mode", choices=("automatic", "database"), default="automatic")
    parser.add_argument("--local-only", action="store_true", help="Use existing Database rows")
    parser.add_argument("--batch", type=int, default=0, help="Number of paired batch positions")
    args = parser.parse_args()
    if args.batch < 0:
        parser.error("--batch must be nonnegative")

    service = ModelService.from_config(data_root=args.data_root)
    point = dict(
        time=args.time, altitude_km=args.altitude, latitude=args.latitude, longitude=args.longitude
    )
    results: dict[str, Any] = {}
    for model, mode in (("nrlmsis21", args.nrlmsis_mode), ("jb2008", args.jb2008_mode)):
        start = perf_counter()
        result = service.calculate(
            model=model, **point, driver_mode=mode, synchronize=not args.local_only
        )
        record = _point_summary(result)
        record["point_wall_seconds"] = perf_counter() - start
        if args.batch:
            samples = point | {
                "latitude": np.linspace(-85, 85, args.batch),
                "longitude": np.linspace(-180, 180, args.batch, endpoint=False),
            }
            durations = []
            for _ in range(3):
                start = perf_counter()
                service.calculate(
                    model=model, **samples, driver_mode=mode, synchronize=not args.local_only
                )
                durations.append(perf_counter() - start)
            record["batch_points"] = args.batch
            record["warm_batch_wall_median_seconds"] = median(durations)
        results[model] = record

    nrl, jb = results["nrlmsis21"], results["jb2008"]
    difference = nrl["density_kg_m3"] - jb["density_kg_m3"]
    comparison = {
        "density_difference_nrlmsis21_minus_jb2008_kg_m3": difference,
        "relative_to_jb2008_percent": 100 * difference / jb["density_kg_m3"],
        "temperature_difference_nrlmsis21_minus_jb2008_k": (
            nrl["temperature_k"] - jb["temperature_k"]
        ),
    }
    print(json.dumps({"point": point, "models": results, "differences": comparison}, indent=2))


if __name__ == "__main__":
    main()
