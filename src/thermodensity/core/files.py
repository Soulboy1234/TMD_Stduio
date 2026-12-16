"""Local atomic file publication and physical file checksums."""

from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import file_digest
from pathlib import Path
from tempfile import NamedTemporaryFile


def file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def portable_path(path: Path, base: Path | None = None) -> str:
    """Serialize a path relative to ``base`` when it belongs to that workspace."""
    root = (base or Path.cwd()).expanduser().resolve()
    resolved = path.expanduser().resolve()
    try:
        return resolved.relative_to(root).as_posix()
    except ValueError:
        return str(resolved)


def resolve_portable_path(value: str, base: Path | None = None) -> Path:
    """Resolve a stored workspace-relative path without changing external paths."""
    path = Path(value).expanduser()
    if path.is_absolute():
        return path.resolve()
    return ((base or Path.cwd()).expanduser().resolve() / path).resolve()


@contextmanager
def atomic_output(path: Path, *, prefix: str | None = None, replace: bool = True) -> Iterator[Path]:
    """Publish a finished sibling file, optionally requiring a new name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=prefix, suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        yield temporary
        if replace:
            temporary.replace(path)
        else:
            # A single filesystem operation: no check-then-replace race.
            path.hardlink_to(temporary)
    finally:
        temporary.unlink(missing_ok=True)
