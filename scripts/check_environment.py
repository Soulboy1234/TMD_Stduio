"""Report the local interpreter, tools, disk availability and runtime packages."""

import os
import pathlib
import platform
import shutil
import subprocess
from importlib.metadata import PackageNotFoundError, version


def report_isolation() -> None:
    """Report injected modules that change standard library behaviour.

    A ``sitecustomize`` or ``usercustomize`` supplied through ``PYTHONPATH`` can
    replace ``pathlib.Path.mkdir`` and other primitives. pytest then fails to
    create its temporary base directory with ``FileExistsError`` even though the
    request uses ``exist_ok=True``. The check is reported, not worked around.
    """

    print(f"PYTHONPATH: {os.environ.get('PYTHONPATH') or '(unset)'}")
    origin = getattr(pathlib.Path.mkdir, "__module__", "") or "(unknown)"
    if origin == "pathlib":
        print("Path.mkdir: standard library")
        return
    print(f"Path.mkdir: replaced by {origin}")
    print("  -> temporary directories may raise FileExistsError; verify with `env -u PYTHONPATH`")


def main() -> None:
    macos_version = platform.mac_ver()[0]
    system = f"macOS {macos_version}" if macos_version else platform.platform()
    print(f"OS: {system}")
    print(f"Architecture: {platform.machine()}")
    print(f"Python: {platform.python_version()}")
    print(f"Disk available: {shutil.disk_usage('.').free / 1024**3:.1f} GiB")
    report_isolation()

    for tool in ("git", "uv"):
        executable = shutil.which(tool)
        if executable is None:
            print(f"{tool}: unavailable")
        else:
            result = subprocess.run(
                [executable, "--version"], check=True, capture_output=True, text=True
            )
            print(result.stdout.strip())
    for package in ("thermodensity-studio", "pyside6", "duckdb", "pydantic-settings"):
        try:
            print(f"{package}: {version(package)}")
        except PackageNotFoundError:
            print(f"{package}: not installed")


if __name__ == "__main__":
    main()
