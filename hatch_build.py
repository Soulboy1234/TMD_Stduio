"""Include the source Git revision in distributions built from this checkout."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        self._revision_directory: TemporaryDirectory[str] | None = None
        root = Path(self.root)
        package_path = Path("src/thermodensity/_build_revision.txt")
        if not (root / ".git").exists():
            # A wheel built from the sdist already has the generated file in src.
            return
        try:
            revision = subprocess.check_output(
                ["git", "-C", str(root), "rev-parse", "HEAD"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=3,
            ).strip()
        except (OSError, subprocess.SubprocessError):
            return
        self._revision_directory = TemporaryDirectory(prefix="thermodensity-revision-")
        source = Path(self._revision_directory.name) / package_path.name
        source.write_text(revision + "\n", encoding="ascii")
        target = package_path if self.target_name == "sdist" else package_path.relative_to("src")
        build_data["force_include"][str(source)] = target.as_posix()

    def finalize(self, version: str, build_data: dict[str, Any], artifact_path: str) -> None:
        if self._revision_directory is not None:
            self._revision_directory.cleanup()
