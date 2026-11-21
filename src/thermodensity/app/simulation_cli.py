"""Compute and export one or two fixed-time global density fields without Qt."""

import argparse
import json
import sys
from pathlib import Path

from thermodensity.core.config import load_settings
from thermodensity.core.exceptions import ThermoDensityError
from thermodensity.core.files import file_sha256
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.schemas import DriverMode, SourceRecord
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.services.export_service import GridExportService
from thermodensity.services.simulation_service import SimulationService
from thermodensity.workers.compute_worker import Progress


def _manual_drivers(path: Path) -> dict[str, dict[str, ManualValue]]:
    path = path.expanduser().resolve()
    source = SourceRecord("user", "manual-json", source_file=str(path), file_hash=file_sha256(path))
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Manual driver JSON must map model IDs to parameters")
    return {
        model: {
            name: ManualValue(entry["values"], entry["unit"], entry["time_tags"], source)
            for name, entry in inputs.items()
        }
        for model, inputs in data.items()
    }


def _progress(update: Progress) -> None:
    model = f" {update.model}" if update.model else ""
    print(f"{update.stage}{model} {update.completed:,}/{update.total:,}", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path)
    parser.add_argument("--output", type=Path, help="Parent directory for a new export bundle")
    parser.add_argument("--time", required=True, help="ISO 8601 timestamp with UTC offset")
    parser.add_argument("--altitude", type=float, required=True, help="Geometric altitude in km")
    parser.add_argument(
        "--model",
        action="append",
        metavar="MODEL[:MODE]",
        help="Repeat for two models. Mode defaults to automatic",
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
    parser.add_argument("--resolution", type=int, choices=(5, 2, 1), default=2)
    parser.add_argument("--chunk-size", type=int, default=1024, help="Grid points per kernel block")
    parser.add_argument("--scale", choices=("log10", "linear"), default="log10")
    parser.add_argument(
        "--projection", choices=("plate_carree", "robinson"), default="plate_carree"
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
        jobs = []
        for spec in model_specs:
            model, _, mode = spec.partition(":")
            jobs.append(
                GridRequest(
                    model,
                    args.time,
                    args.altitude,
                    GlobalGrid(args.resolution),
                    driver_mode=DriverMode(mode or "automatic"),
                    synchronize=not args.local_only,
                    chunk_size=args.chunk_size,
                    model_options=options.pop(model, {}),
                )
            )
        if options:
            raise ValueError("Model options include a model outside this task")
        manual = _manual_drivers(args.manual_drivers) if args.manual_drivers else None
        settings = load_settings()
        root = args.data_root or settings.data_root
        service = SimulationService.from_config(data_root=root)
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
