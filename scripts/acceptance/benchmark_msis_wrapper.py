"""Offline MSIS Python-wrapper benchmark. The native kernel is always synthetic."""

import argparse
import json
import platform
import statistics
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import perf_counter
from typing import Any
from unittest.mock import patch

import numpy as np

from thermodensity.core.config import AppSettings
from thermodensity.orbit.schemas import EnvironmentConfig
from thermodensity.services.desktop_workspace import DesktopWorkspace


def benchmark(count: int, repeats: int) -> dict[str, object]:
    start = datetime(2025, 1, 1, tzinfo=UTC)
    values = {
        "F10.7": ("sfu", [100]),
        "F10.7_81d": ("sfu", [110]),
        "Ap": ("index", [4]),
        "ap_history": ("index", [4] * 6),
    }
    config = EnvironmentConfig.model_validate(
        {
            "kind": "model",
            "scenario": "hypothetical",
            "source": "synthetic benchmark",
            "model": "nrlmsis21",
            "valid_start": start,
            "valid_end": start + timedelta(days=1),
            "drivers": [
                (name, [{"value": value, "unit": unit, "source": "synthetic"} for value in parts])
                for name, (unit, parts) in values.items()
            ],
        }
    )

    def kernel(dates: Any, *args: Any, **kwargs: Any) -> Any:
        result = np.ones((len(dates), 11))
        result[:, 0] = 4e-12
        result[:, -1] = 1000
        return result

    timings = []
    with tempfile.TemporaryDirectory(prefix="msis-wrapper-") as root:
        workspace = DesktopWorkspace.open(AppSettings(data_root=Path(root)))
        try:
            with patch("thermodensity.models.nrlmsis21.pymsis.calculate", kernel):
                environment = workspace.simulation.models.prepare_orbit_evaluator(
                    config, (start, config.valid_end)
                )
                for _ in range(repeats):
                    began = perf_counter()
                    for i in range(count):
                        environment.sample(
                            start + timedelta(seconds=i * 0.123), 20, 30, 400000 + i * 0.01
                        )
                    timings.append(perf_counter() - began)
        finally:
            workspace.close()
    return {
        "kind": "synthetic kernel; Python wrapper only, not native model performance",
        "python": platform.python_version(),
        "platform": platform.system(),
        "samples": count,
        "repeats": repeats,
        "seconds": timings,
        "median_seconds": statistics.median(timings),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=2000)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 1 <= args.count <= 50000 or not 1 <= args.repeats <= 10:
        parser.error("count must be 1–50000 and repeats 1–10")
    result = benchmark(args.count, args.repeats)
    body = json.dumps(result, indent=2) + "\n"
    if args.output:
        with args.output.open("x") as stream:
            stream.write(body)
    print(body)


if __name__ == "__main__":
    main()
