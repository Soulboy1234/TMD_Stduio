"""Offline constant-density performance evidence, always in isolated temporary roots."""

import argparse
import importlib
import json
import platform
import subprocess
import sys
import tempfile
from datetime import timedelta
from pathlib import Path
from threading import Event
from typing import Any

from thermodensity.core.config import AppSettings
from thermodensity.services.desktop_workspace import DesktopWorkspace


def worker(days: float) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="thermodensity-orbit-benchmark-") as directory:
        return _measure(days, Path(directory))


def _measure(days: float, root: Path) -> dict[str, Any]:
    payload = json.loads(
        (Path(__file__).parents[2] / "tests/fixtures/orbit/synthetic_request.json").read_text()
    )
    from thermodensity.orbit.time_system import utc

    end = utc(payload["initial_state"]["epoch"]) + timedelta(days=days)
    payload.update(end=end.isoformat(), output_step_s=60)
    payload["environment"]["valid_end"] = end.isoformat()
    payload["forces"] = {"j2": True, "drag": True, "corotation": True}
    workspace = DesktopWorkspace.open(AppSettings(data_root=root))
    try:
        result = workspace.orbit.run(payload, Event(), lambda _: None)
        manifest = result["manifest"]
        peak = None
        if sys.platform != "win32":
            resource = importlib.import_module("resource")
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            if sys.platform != "darwin":
                peak *= 1024
        return {
            "days": days,
            "kind": "synthetic constant density, no native atmospheric kernel",
            "status": manifest["status"],
            "sample_count": manifest["sample_count"],
            "diagnostics": {
                key: value
                for key, value in manifest["diagnostics"].items()
                if key != "orbit_statistics"
            },
            "peak_process_rss_bytes": peak,
            "trajectory_bytes": (
                workspace.orbit.store.directory(result["run_id"]) / "trajectory.nc"
            )
            .stat()
            .st_size,
            "versions": manifest["versions"],
            "code_revision": manifest["code_revision"],
        }
    finally:
        workspace.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=float, nargs="+", default=[1])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", type=float)
    args = parser.parse_args()
    if args.worker is not None:
        print(json.dumps(worker(args.worker)))
        return
    rows = []
    for days in args.days:
        process = subprocess.run(
            [sys.executable, __file__, "--worker", str(days)],
            capture_output=True,
            text=True,
            check=True,
        )
        row = json.loads(process.stdout)
        rows.append(row)
        print(json.dumps(row), flush=True)
    if args.output:
        with args.output.open("x") as stream:
            json.dump(
                {
                    "platform": platform.platform(),
                    "machine": platform.machine(),
                    "purpose": "synthetic offline performance; "
                    "no native-model or real-orbit accuracy claim",
                    "cases": rows,
                },
                stream,
                indent=2,
            )
            stream.write("\n")


if __name__ == "__main__":
    main()
