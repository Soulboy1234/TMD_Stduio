"""Compute and export one or two fixed-time global density fields."""

import argparse
import json
import sys
from pathlib import Path

from thermodensity import __version__
from thermodensity.core.config import load_settings
from thermodensity.core.exceptions import ThermoDensityError
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.schemas import DriverInterpolation, DriverMode
from thermodensity.services.export_service import GridExportService
from thermodensity.services.manual_drivers import load_manual_drivers
from thermodensity.services.simulation_service import SimulationService
from thermodensity.workers.compute_worker import Progress


def _progress(update: Progress) -> None:
    model = f" {update.model}" if update.model else ""
    print(f"{update.stage}{model} {update.completed:,}/{update.total:,}", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--data-root", type=Path)
    parser.add_argument("--output", type=Path, help="Parent directory for a new export bundle")
    parser.add_argument("--time", required=True, help="ISO 8601 timestamp with UTC offset")
    parser.add_argument("--altitude", type=float, required=True, help="Geometric altitude in km")
    parser.add_argument(
        "--model",
        action="append",
        metavar="MODEL[:MODE]",
        help="Repeat for two models. Mode defaults to the model preference (TMD: database)",
    )
    parser.add_argument(
        "--model-option",
        action="append",
        metavar="MODEL:KEY=VALUE",
        default=[],
    )
    parser.add_argument(
        "--manual-drivers", type=Path, help="Explicit driver values, units and UTC tags"
    )
    parser.add_argument(
        "--local-only", action="store_true", help="Disable synchronization in Database mode"
    )
    parser.add_argument(
        "--driver-interpolation",
        choices=tuple(DriverInterpolation),
        default=None,
        help=(
            "Driver time mapping. Defaults to minute_linear for TMD Database, "
            "linear for geomagnetic_activity=storm_interp, step otherwise"
        ),
    )
    parser.add_argument("--resolution", type=int, choices=(5, 2, 1), default=2)
    parser.add_argument("--chunk-size", type=int, default=1024, help="Grid points per kernel block")
    parser.add_argument("--scale", choices=("log10", "linear"), default="log10")
    parser.add_argument(
        "--projection",
        choices=("plate_carree", "robinson"),
        default="plate_carree",
        help="Map projection for the exported PNG",
    )
    parser.add_argument("--progress", action="store_true")
    args = parser.parse_args()
    try:
        model_specs = args.model or ["nrlmsis21", "jb2008"]
        if len(model_specs) > 2:
            raise ValueError("Select up to two models")
        options: dict[str, dict[str, str]] = {}
        for option in args.model_option:
            model, assignments = option.split(":", 1)
            name, value = assignments.split("=", 1)
            options.setdefault(model, {})[name] = value
        settings = load_settings()
        root = args.data_root or settings.data_root
        service = SimulationService.from_config(data_root=root)
        jobs = []
        for spec in model_specs:
            model, _, mode = spec.partition(":")
            model_options = options.pop(model, {})
            driver_mode = (
                DriverMode(mode)
                if mode
                else service.models.registry.get(model).get_metadata().default_driver_mode
            )
            interpolation = args.driver_interpolation
            if interpolation is None:
                if model_options.get("geomagnetic_activity") == "storm_interp":
                    interpolation = DriverInterpolation.LINEAR
                elif driver_mode == DriverMode.DATABASE:
                    interpolation = (
                        service.models.registry.get(model)
                        .get_metadata()
                        .default_database_interpolation
                    )
                else:
                    interpolation = DriverInterpolation.STEP
            jobs.append(
                GridRequest(
                    model,
                    args.time,
                    args.altitude,
                    GlobalGrid(args.resolution),
                    driver_mode=driver_mode,
                    driver_interpolation=interpolation,
                    synchronize=not args.local_only,
                    chunk_size=args.chunk_size,
                    model_options=model_options,
                )
            )
        if options:
            raise ValueError("Model options include a model outside this task")
        manual = load_manual_drivers(args.manual_drivers) if args.manual_drivers else None
        task = service.create_task(jobs, manual, progress=_progress if args.progress else None)
        fields = task.run()
        bundle = GridExportService(service.history).export(
            fields,
            args.output or root / "exports",
            projection=args.projection,
            scale=args.scale,
        )
    except KeyboardInterrupt:
        print("Global simulation interrupted", file=sys.stderr)
        return 130
    except (ThermoDensityError, OSError, ValueError, KeyError, AttributeError, TypeError) as error:
        extra = f" (run {error.run_id})" if hasattr(error, "run_id") else ""
        print(f"{error}{extra}", file=sys.stderr)
        return 1
    summary = json.loads((bundle / "summary.json").read_text(encoding="utf-8"))
    for warning in summary["map_warnings"]:
        print(warning, file=sys.stderr)
    print(
        json.dumps(
            {"task_id": task.task_id, "run_ids": [f.run_id for f in fields], "bundle": str(bundle)}
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
