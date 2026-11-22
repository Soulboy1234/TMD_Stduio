"""Map recorded local storage paths after restoring a workspace."""

import json
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from thermodensity.core.exceptions import StorageError

RELOCATION_FILE = ".thermodensity-relocated.json"


def relative_file(value: str) -> PurePosixPath:
    path = PurePosixPath(value)
    if (
        not path.parts
        or path.is_absolute()
        or value != path.as_posix()
        or ".." in path.parts
        or "\\" in value
        or ":" in value
        or "\x00" in value
    ):
        raise StorageError(f"Invalid workspace-relative path: {value!r}")
    return path


def _path_flavor(value: str) -> PurePosixPath | PureWindowsPath:
    if PureWindowsPath(value).is_absolute():
        return PureWindowsPath(value)
    return PurePosixPath(value)


@dataclass(frozen=True)
class WorkspacePaths:
    root: Path
    previous_roots: tuple[str, ...] = ()

    @classmethod
    def open(cls, root: Path) -> "WorkspacePaths":
        root = root.resolve()
        marker = root / RELOCATION_FILE
        if not marker.exists():
            return cls(root)
        try:
            payload = json.loads(marker.read_text(encoding="utf-8"))
            sources = payload["previous_roots"]
            if payload["version"] != 1 or not isinstance(sources, list):
                raise ValueError("invalid relocation metadata")
            if not all(
                isinstance(source, str) and _path_flavor(source).is_absolute() for source in sources
            ):
                raise ValueError("invalid previous data root")
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise StorageError(f"Cannot read workspace relocation metadata: {error}") from error
        return cls(root, tuple(sources))

    @property
    def recorded_roots(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys((str(self.root), *self.previous_roots)))

    def relative(self, value: str) -> PurePosixPath | None:
        path = _path_flavor(value)
        if not path.is_absolute():
            return relative_file(value)
        roots = sorted(map(_path_flavor, self.recorded_roots), key=lambda p: -len(p.parts))
        for root in roots:
            if type(root) is type(path) and path.is_relative_to(root):
                return relative_file(path.relative_to(root).as_posix())
        return None

    def local(self, value: str) -> Path:
        part = self.relative(value)
        return self.root / part if part is not None else Path(value)
