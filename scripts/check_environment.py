"""Report the local interpreter, tools, disk availability and runtime packages."""

import platform
import shutil
import subprocess
from importlib.metadata import PackageNotFoundError, version


def main() -> None:
    macos_version = platform.mac_ver()[0]
    system = f"macOS {macos_version}" if macos_version else platform.platform()
    print(f"OS: {system}")
    print(f"Architecture: {platform.machine()}")
    print(f"Python: {platform.python_version()}")
    print(f"Disk available: {shutil.disk_usage('.').free / 1024**3:.1f} GiB")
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
