"""Run offline submission checks or the full non-native merge suite."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "src" / "thermodensity"
# Modules loaded from a dependency under a private package name are external
# code. Measure the same source directory that coverage_summary inventories.
COVERAGE_ARG = "--cov=src/thermodensity"
# Statement and branch floors are independent. Retain the pre-branch metric.
COMBINED_MINIMUM = 97
COVERAGE_FLOORS = {
    "total": (97, 90),
    "compute": (99, 95),
    "core": (99, 95),
    "orbit": (98, 95),
    "models": (98, 95),
    "data": (97, 95),
}
UV = ["uv", "run", "--offline", "--locked", "--no-sync"]


def commands(fast: bool) -> list[list[str]]:
    checks = [
        ["uv", "lock", "--check", "--offline"],
        [*UV, "pre-commit", "run", "--all-files"],
        ["git", "diff", "--check", "HEAD"],
    ]
    if fast:
        return checks
    checks.append(
        [
            *UV,
            "python",
            "-m",
            "pytest",
            "-q",
            "-m",
            "not native_model",
            COVERAGE_ARG,
            "--cov-branch",
            "--cov-report=term-missing",
            "--tb=short",
        ]
    )
    # Keep entry points explicit. Removing a suite must fail the gate.
    for name in (
        "chart-views",
        "density-results",
        "orbit-comparison-3d",
        "orbit-comparison",
        "orbit-earth",
        "orbit-plots",
        "orbit-ui",
        "result-selection",
        "view-gestures",
        "studio-interface",
    ):
        checks.append(["node", f"tests/js/{name}.cjs"])
    checks.append([*UV, "python", "scripts/acceptance/verify_web_console.py", "--clean"])
    return checks


def coverage_metric(covered: int, total: int, minimum: int) -> dict[str, object]:
    if type(covered) is not int or type(total) is not int or not 0 <= covered <= total or not total:
        raise ValueError("Invalid coverage counts")
    return {
        "covered": covered,
        "total": total,
        "percent": round(100 * covered / total, 2),
        "minimum": minimum,
        "passed": covered * 100 >= minimum * total,
    }


def coverage_summary(data: dict[str, Any]) -> dict[str, Any]:
    """Aggregate raw counts by source area, including files with no hits."""
    if data["meta"]["branch_coverage"] is not True:
        raise ValueError("Missing branch coverage")
    files = {(ROOT / name).resolve(): row["summary"] for name, row in data["files"].items()}
    if not files or files.keys() != set(SOURCE.rglob("*.py")):
        raise ValueError("Coverage source inventory differs from the application")
    totals = {scope: [0, 0, 0, 0] for scope in COVERAGE_FLOORS}
    for path, row in files.items():
        scope = path.relative_to(SOURCE).parts[0]
        values = [
            row["covered_lines"],
            row["num_statements"],
            row["covered_branches"],
            row["num_branches"],
        ]
        if (
            any(type(number) is not int or number < 0 for number in values)
            or values[0] > values[1]
            or values[2] > values[3]
        ):
            raise ValueError(f"Invalid coverage counts for {path}")
        for i, number in enumerate(values):
            totals["total"][i] += number
            if scope in totals and scope != "total":
                totals[scope][i] += number

    summary: dict[str, Any] = {"passed": True}
    for scope, (statement_floor, branch_floor) in COVERAGE_FLOORS.items():
        lines, statements, arcs, branches = totals[scope]
        metrics = {
            "statements": coverage_metric(lines, statements, statement_floor),
            "branches": coverage_metric(arcs, branches, branch_floor),
        }
        if scope == "total":
            metrics["combined"] = coverage_metric(
                lines + arcs, statements + branches, COMBINED_MINIMUM
            )
        summary[scope] = metrics
        for name, result in metrics.items():
            passed = result["passed"]
            if not passed:
                summary["passed"] = False
            print(
                f"{scope} {name}: {result['covered']}/{result['total']} "
                f"({result['percent']}%, minimum {result['minimum']}%) "
                f"{'PASS' if passed else 'FAIL'}",
                flush=True,
            )
    return summary


def read_coverage(path: Path) -> dict[str, Any]:
    try:
        return coverage_summary(json.loads(path.read_text("utf-8")))
    except (OSError, ValueError, AttributeError, KeyError, TypeError) as error:
        raise ValueError(f"Missing or invalid coverage report: {error}") from error


def revision() -> dict[str, object]:
    def git(*args: str) -> bytes:
        return subprocess.check_output(["git", *args], cwd=ROOT)

    status = git("status", "--porcelain=v1", "-z", "-uall")
    fingerprint = hashlib.sha256(status)
    fingerprint.update(git("diff", "--binary", "--no-ext-diff", "HEAD"))
    # New code can change without changing its porcelain status or git diff.
    for raw in git("ls-files", "-z", "--others", "--exclude-standard").split(b"\0"):
        if not raw:
            continue
        path = ROOT / os.fsdecode(raw)
        if path.suffix.lower() not in {
            ".py",
            ".js",
            ".cjs",
            ".html",
            ".css",
            ".md",
            ".yaml",
            ".yml",
            ".toml",
            ".json",
            ".svg",
            ".lock",
        }:
            continue
        fingerprint.update(raw + b"\0")
        if path.is_symlink():
            fingerprint.update(os.fsencode(os.readlink(path)))
        elif path.is_file():
            with path.open("rb") as source:
                fingerprint.update(hashlib.file_digest(source, "sha256").digest())
    return {
        "head": git("rev-parse", "HEAD").decode().strip(),
        "dirty": bool(status),
        "changes_sha256": fingerprint.hexdigest(),
        "lock_sha256": hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest(),
    }


def tool_version(*args: str) -> str | None:
    try:
        return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fast", action="store_true", help="submission checks only")
    parser.add_argument("--review", help="existing review reference, if available")
    parser.add_argument("--json", type=Path, help="new evidence file, default audit/check-UTC.json")
    args = parser.parse_args(argv)
    now = datetime.now(UTC)
    output = args.json or ROOT / "audit" / f"check-{now:%Y%m%dT%H%M%S%fZ}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    exclusions = ["native_model", "live providers", "independent scientific and release validation"]
    if args.fast:
        exclusions += ["full pytest", "Node", "Chrome", "console workflows"]
    results: list[dict[str, object]] = []
    report: dict[str, object] = {
        "started_utc": now.isoformat(),
        "scope": "fast" if args.fast else "full",
        "status": "failed",
        "review": args.review,
        "exclusions": exclusions,
        "checks": results,
    }
    env = {k: v for k, v in os.environ.items() if not k.startswith(("THERMODENSITY_", "COVERAGE_"))}
    # An interactive shell's skip list or pytest selectors must not narrow this run.
    for name in ("SKIP", "PYTEST_ADDOPTS", "PYTHONOPTIMIZE"):
        env.pop(name, None)
    env["PYTHONPATH"] = str(ROOT / "src")
    env["UV_NO_SYNC"] = "1"
    env["UV_OFFLINE"] = "1"
    env["UV_PYTHON_DOWNLOADS"] = "never"
    print(f"Evidence: {output}", flush=True)
    # Exclusive creation prevents replacing a previous run or a user file.
    with output.open("x", encoding="utf-8") as stream, TemporaryDirectory() as scratch:
        env["COVERAGE_FILE"] = str(Path(scratch) / ".coverage")
        try:
            start = revision()
            report.update(start)
            hook = tool_version("git", "rev-parse", "--git-path", "hooks/pre-commit")
            report["hook_executable"] = bool(hook and os.access(ROOT / hook, os.X_OK))
            report["tools"] = {
                "python": platform.python_version(),
                "system": platform.system(),
                "machine": platform.machine(),
                "uv": tool_version("uv", "--version"),
                "node": tool_version("node", "--version"),
                "playwright": tool_version(
                    "node", "-p", "require('playwright/package.json').version"
                ),
                "pre_commit": version("pre-commit"),
            }
            coverage_path = Path(scratch) / "coverage.json"
            for command in commands(args.fast):
                measure = COVERAGE_ARG in command
                if measure:
                    command = [*command, f"--cov-report=json:{coverage_path}"]
                print("+", *command, flush=True)
                began = time.monotonic()
                try:
                    code = subprocess.run(command, cwd=ROOT, env=env).returncode
                except OSError as error:
                    print(error, file=sys.stderr)
                    code = 127
                results.append(
                    {
                        "command": command,
                        "exit_code": code,
                        "seconds": round(time.monotonic() - began, 3),
                    }
                )
                if code:
                    break
                if measure:
                    summary = read_coverage(coverage_path)
                    report["coverage"] = summary
                    if not summary["passed"]:
                        report["error"] = "Coverage below minimum"
                        break
            else:
                if not args.fast and "coverage" not in report:
                    raise ValueError("Full gate requires coverage evidence")
                end = revision()
                if start == end:
                    report["status"] = "passed"
                else:
                    report["end_revision"] = end
                    print("Revision or worktree changed during checks", file=sys.stderr)
        except (OSError, subprocess.CalledProcessError, ImportError, ValueError) as error:
            report["error"] = type(error).__name__
            if isinstance(error, ValueError):
                report["error_detail"] = str(error)
            print(error, file=sys.stderr)
        finally:
            report["finished_utc"] = datetime.now(UTC).isoformat()
            json.dump(report, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
    return int(report["status"] != "passed")


if __name__ == "__main__":
    sys.exit(main())
