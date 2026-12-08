"""Create Windows desktop and Start Menu shortcuts for the local console.

The shortcut runs the project virtual environment directly, so double-clicking
it behaves like the retired macOS bundle: the console starts, the browser opens,
and no terminal window stays in the foreground.
"""

import argparse
import json
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import NoReturn

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DESCRIPTION = "ThermoDensity Studio local console"
LOCATIONS = ("desktop", "start-menu", "both")


@dataclass(frozen=True)
class ShortcutSpec:
    name: str
    target: str
    arguments: str
    working_directory: str
    icon: str
    description: str
    location: str


def build_spec(
    project_root: Path,
    *,
    name: str = "ThermoDensity Studio",
    console: bool = False,
    icon: Path | None = None,
    location: str = "both",
) -> ShortcutSpec:
    if sys.platform != "win32":
        raise SystemExit(
            "此脚本只能在 Windows 上创建快捷方式。请在目标机运行 "
            "`python scripts/create_windows_shortcut.py`，或双击项目根目录的 start-windows.cmd。"
        )
    executable = "python.exe" if console else "pythonw.exe"
    python = project_root / ".venv" / "Scripts" / executable
    if not python.is_file():
        raise SystemExit(
            f"找不到 {python}。请先在项目根目录执行 `uv sync --locked --python 3.11`。"
        )
    if location not in LOCATIONS:
        raise SystemExit(f"未知位置 {location}；可选 {', '.join(LOCATIONS)}。")
    icon_path = icon if icon is not None else python
    return ShortcutSpec(
        name=name,
        target=str(python),
        arguments="-m thermodensity",
        working_directory=str(project_root),
        icon=str(icon_path),
        description=DESCRIPTION,
        location=location,
    )


def powershell_script(spec: ShortcutSpec) -> str:
    def quote(value: str) -> str:
        return "'" + value.replace("'", "''") + "'"

    return "\n".join(
        (
            "$ErrorActionPreference = 'Stop'",
            "$shell = New-Object -ComObject WScript.Shell",
            "$targets = @()",
            f"if ({quote(spec.location)} -in @('desktop', 'both')) {{",
            "  $targets += Join-Path ([Environment]::GetFolderPath('Desktop')) "
            f"({quote(spec.name + '.lnk')})",
            "}",
            f"if ({quote(spec.location)} -in @('start-menu', 'both')) {{",
            "  $targets += Join-Path ([Environment]::GetFolderPath('Programs')) "
            f"({quote(spec.name + '.lnk')})",
            "}",
            "foreach ($path in $targets) {",
            "  $shortcut = $shell.CreateShortcut($path)",
            f"  $shortcut.TargetPath = {quote(spec.target)}",
            f"  $shortcut.Arguments = {quote(spec.arguments)}",
            f"  $shortcut.WorkingDirectory = {quote(spec.working_directory)}",
            f"  $shortcut.IconLocation = {quote(spec.icon + ',0')}",
            f"  $shortcut.Description = {quote(spec.description)}",
            "  $shortcut.WindowStyle = 7",
            "  $shortcut.Save()",
            "  Write-Output $path",
            "}",
        )
    )


def create(spec: ShortcutSpec) -> list[str]:
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            powershell_script(spec),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode != 0:
        raise SystemExit(f"创建快捷方式失败：{result.stderr.strip() or result.stdout.strip()}")
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--name", default="ThermoDensity Studio")
    parser.add_argument("--location", choices=LOCATIONS, default="both")
    parser.add_argument("--icon", type=Path, help="Optional .ico file; defaults to the interpreter")
    parser.add_argument(
        "--console", action="store_true", help="Use python.exe and keep a console window"
    )
    parser.add_argument("--dry-run", action="store_true", help="Print the shortcut spec only")
    args = parser.parse_args(argv)

    project_root = args.project_root.expanduser().resolve()
    if args.dry_run:
        spec = _dry_run_spec(project_root, args)
        print(json.dumps(asdict(spec), ensure_ascii=False, indent=2))
        return 0
    spec = build_spec(
        project_root,
        name=args.name,
        console=args.console,
        icon=args.icon,
        location=args.location,
    )
    paths = create(spec)
    for path in paths:
        print(path)
    return 0


def _dry_run_spec(project_root: Path, args: argparse.Namespace) -> ShortcutSpec:
    executable = "python.exe" if args.console else "pythonw.exe"
    python = project_root / ".venv" / "Scripts" / executable
    return ShortcutSpec(
        name=args.name,
        target=str(python),
        arguments="-m thermodensity",
        working_directory=str(project_root),
        icon=str(args.icon or python),
        description=DESCRIPTION,
        location=args.location,
    )


def _never() -> NoReturn:
    raise AssertionError("unreachable")


if __name__ == "__main__":
    raise SystemExit(main())
