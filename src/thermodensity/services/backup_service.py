"""Publish and restore verified, portable local workspace snapshots."""

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from shutil import copy2, disk_usage
from tempfile import TemporaryDirectory
from typing import Literal

import duckdb
from pydantic import BaseModel, ConfigDict, Field

from thermodensity import __version__
from thermodensity.core.exceptions import StorageError
from thermodensity.core.files import file_sha256
from thermodensity.core.workspace_lock import workspace_lock
from thermodensity.core.workspace_paths import RELOCATION_FILE, WorkspacePaths, relative_file
from thermodensity.data.database.backup import StoredFile, file_references, schema_version
from thermodensity.data.database.schema import connect, initialize_database
from thermodensity.data.repositories.model_runs import ModelRunRepository
from thermodensity.services.perturbation_store import unpublished_perturbation, verify_perturbations

_DATABASE = "db/thermodensity.duckdb"
_MANIFEST = "manifest.json"
_PAYLOAD = "files"
_DATA_DIRS = (
    "raw",
    "processed",
    "cache",
    "exports",
    "map-assets",
    "orbits",
    "orbit_inputs",
    "perturbations",
)
_DIGEST_PATTERN = "^[0-9a-f]{64}$"


class SnapshotFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    path: str
    size: int = Field(ge=0)
    sha256: str = Field(pattern=_DIGEST_PATTERN)


class ExternalFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    path: str
    sha256: str | None = Field(pattern=_DIGEST_PATTERN)
    role: str


class BackupManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    format: Literal["thermodensity-workspace"] = "thermodensity-workspace"
    version: Literal[1] = 1
    created_at: datetime
    software_version: str
    database_schema: int = Field(ge=1)
    recorded_roots: tuple[str, ...]
    files: tuple[SnapshotFile, ...]
    external_files: tuple[ExternalFile, ...]
    case_aliases: dict[str, str] = Field(default_factory=dict)


def _files(base: Path, directory: Path) -> Iterator[str]:
    if directory.is_symlink():
        raise StorageError(f"Workspace snapshots require a regular directory: {directory}")
    if not directory.exists():
        return
    for item in sorted(directory.iterdir()):
        if item.is_symlink():
            raise StorageError(f"Workspace snapshots cannot contain symlinks: {item}")
        if item.is_dir():
            yield from _files(base, item)
        elif item.is_file():
            yield item.relative_to(base).as_posix()
        else:
            raise StorageError(f"Workspace snapshots require a regular file: {item}")


def _regular_file(root: Path, name: str) -> Path:
    path = root / relative_file(name)
    if not path.is_file() or any(
        part.is_symlink() for part in (path, *path.parents) if part.is_relative_to(root)
    ):
        raise StorageError(f"Missing or unsafe workspace file: {path}")
    return path


def _disjoint(source: Path, destination: Path) -> None:
    if source.is_relative_to(destination) or destination.is_relative_to(source):
        raise StorageError("Snapshot and data root must be separate directories")


def _destination(path: Path) -> Path:
    expanded = path.expanduser()
    if expanded.is_symlink():
        raise StorageError(f"Destination already exists: {expanded}")
    return expanded.resolve()


@contextmanager
def _publish_to(destination: Path) -> Iterator[Path]:
    if destination.exists() or destination.is_symlink():
        raise StorageError(f"Destination already exists: {destination}")
    try:
        with TemporaryDirectory(prefix=".thermodensity-snapshot-", dir=destination.parent) as name:
            stage = Path(name) / "snapshot"
            stage.mkdir()
            yield stage
            if destination.exists() or destination.is_symlink():
                raise StorageError(f"Destination already exists: {destination}")
            stage.rename(destination)
    except OSError as error:
        raise StorageError(f"Cannot publish snapshot to {destination}: {error}") from error


def _ensure_space(files: list[Path], stage: Path) -> None:
    required = sum(path.stat().st_size for path in files)
    if disk_usage(stage).free < required:
        raise StorageError(f"Insufficient free space for {required:,} bytes at {stage.parent}")


def _set_references(root: Path) -> Iterator[StoredFile]:
    manifest = root / "cache" / "jb2008" / "snapshots.json"
    if manifest.exists() or manifest.is_symlink():
        try:
            document = _regular_file(root, "cache/jb2008/snapshots.json").read_text(
                encoding="utf-8"
            )
            records = json.loads(document)
            for product, record in zip(("SOLFSMY.TXT", "DTCFILE.TXT"), records, strict=True):
                path = f"raw/jb2008/{product}/{record['sha256']}.raw"
                if record["path"] != path:
                    raise ValueError(f"Unexpected file path for {product}")
                yield StoredFile(path, record["sha256"], "set_snapshot")
        except (ValueError, TypeError, KeyError) as error:
            raise StorageError(f"Invalid SET snapshot manifest: {error}") from error


def _actual_spelling(root: Path, name: str) -> str:
    """Record the spelling returned by the filesystem (macOS may alias Ap and ap)."""
    directory = root
    if not (root / name).exists():
        return name
    for part in relative_file(name).parts:
        requested = directory / part
        matches = [
            entry for entry in directory.iterdir() if entry.name.casefold() == part.casefold()
        ]
        directory = next(
            (entry for entry in matches if entry.name == part),
            next((entry for entry in matches if entry.samefile(requested)), requested),
        )
    return directory.relative_to(root).as_posix()


def _snapshot_inputs(
    paths: WorkspacePaths,
    references: Iterator[StoredFile],
    *,
    aliases: dict[str, str] | None = None,
) -> tuple[dict[str, set[str]], tuple[ExternalFile, ...], dict[str, str]]:
    included: dict[str, set[str]] = {_DATABASE: set()}
    for folder in _DATA_DIRS:
        for name in _files(paths.root, paths.root / folder):
            if _transient(paths.root, name):
                continue
            # An orbit asset's filename is its original SHA-256. Do not bless
            # an already damaged input by recording a new digest at backup time.
            filename = Path(name).name
            if folder == "orbit_inputs" and re.fullmatch(_DIGEST_PATTERN, filename):
                included[name] = {filename}
            else:
                included[name] = set()
    external: set[StoredFile] = set()
    found_aliases: dict[str, str] = {}
    for reference in references:
        part = paths.relative(reference.path)
        if part is None:
            external.add(reference)
            continue
        name = part.as_posix()
        actual = (
            aliases.get(name, name)
            if aliases is not None
            else name
            if name in included
            else _actual_spelling(paths.root, name)
        )
        if actual != name:
            found_aliases[name] = actual
        hashes = included.setdefault(actual, set())
        if reference.sha256 is not None:
            hashes.add(reference.sha256)
    external_files = tuple(
        ExternalFile(**asdict(item))
        for item in sorted(external, key=lambda item: (item.path, item.role, item.sha256 or ""))
    )
    return included, external_files, found_aliases


def _transient(root: Path, name: str) -> bool:
    parts = Path(name).parts
    if parts[0] == "orbits" and len(parts) > 2:
        # Published partial runs have a normal directory and must be backed up.
        return (parts[1].startswith(".") and parts[1].endswith(".partial")) or parts[-1].endswith(
            ".tmp"
        )
    if parts[0] == "orbit_inputs":
        return parts[-1].endswith(".tmp") or bool(re.fullmatch(r"upload-[0-9a-f]{32}", parts[-1]))
    if parts[0] == "perturbations":
        return parts[-1].endswith(".tmp") or (
            len(parts) == 2 and unpublished_perturbation(root / name)
        )
    if parts[:2] == ("cache", "model_results"):
        return parts[-1].startswith(".thermodensity-grid-") and parts[-1].endswith(".tmp")
    if parts[0] == "exports" and len(parts) > 2:
        return any(part.startswith(".thermodensity-export-") for part in parts[1:-1]) or (
            parts[-2].startswith("grid-")
            and ((root / name).parent / "summary.json.pending").is_file()
        )
    return False


def create_backup(
    root: Path, destination: Path, *, previous_root: Path | None = None
) -> BackupManifest:
    """Checkpoint the validated database while the matching files are frozen."""
    paths = WorkspacePaths.open(root)
    if previous_root is not None:
        previous = str(previous_root.expanduser().absolute())
        paths = WorkspacePaths(paths.root, (*paths.previous_roots, previous))
    destination = _destination(destination)
    _disjoint(paths.root, destination)
    database = _regular_file(paths.root, _DATABASE)
    with workspace_lock(paths.root), _publish_to(destination) as stage:
        with connect(database) as connection:
            connection.execute("CHECKPOINT")
            if database.with_suffix(database.suffix + ".wal").exists():
                raise StorageError("DuckDB still has a WAL after checkpoint. Close other writers.")
            version = schema_version(connection)
            if version >= 3:
                ModelRunRepository(database).recover_exports(paths.root / "exports", paths=paths)
            included, external, aliases = _snapshot_inputs(
                paths, _all_references(connection, version, paths.root)
            )
            files = {name: _regular_file(paths.root, name) for name in sorted(included)}
            _ensure_space(list(files.values()), stage)
            entries = []
            for name, original in files.items():
                target = stage / _PAYLOAD / name
                target.parent.mkdir(parents=True, exist_ok=True)
                copy2(original, target)
                digest = file_sha256(target)
                if included[name] and included[name] != {digest}:
                    raise StorageError(f"Recorded checksum does not match workspace file: {name}")
                entries.append(SnapshotFile(path=name, size=target.stat().st_size, sha256=digest))
        manifest = BackupManifest(
            created_at=datetime.now(UTC),
            software_version=__version__,
            database_schema=version,
            recorded_roots=paths.recorded_roots,
            files=tuple(entries),
            external_files=external,
            case_aliases=aliases,
        )
        (stage / _MANIFEST).write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
        verify_backup(stage)
    return manifest


def _all_references(
    connection: duckdb.DuckDBPyConnection, version: int, root: Path
) -> Iterator[StoredFile]:
    yield from file_references(connection, version)
    yield from _set_references(root)


def _verify_inventory(payload: Path, manifest: BackupManifest) -> None:
    paths = [entry.path for entry in manifest.files]
    for name in paths:
        relative_file(name)
    actual = set(_files(payload, payload))
    expected = set(paths)
    if len(paths) != len(expected) or actual != expected:
        raise StorageError(
            "Backup file inventory does not match the manifest "
            f"(missing: {sorted(expected - actual)[:5]}, extra: {sorted(actual - expected)[:5]})"
        )
    if _DATABASE not in paths:
        raise StorageError("Backup file inventory has no DuckDB database")
    for entry in manifest.files:
        path = _regular_file(payload, entry.path)
        if path.stat().st_size != entry.size or file_sha256(path) != entry.sha256:
            raise StorageError(f"Backup file checksum or size mismatch: {entry.path}")
    verify_perturbations(payload / "perturbations")


def verify_backup(snapshot: Path) -> BackupManifest:
    snapshot = snapshot.expanduser().resolve()
    try:
        manifest = BackupManifest.model_validate_json(
            _regular_file(snapshot, _MANIFEST).read_bytes()
        )
        if not {"format", "version"} <= manifest.model_fields_set:
            raise StorageError("Backup manifest must declare format and version")
        payload = snapshot / _PAYLOAD
        _verify_inventory(payload, manifest)
        with duckdb.connect(str(payload / _DATABASE), read_only=True) as connection:
            connection.execute("SET schema = 'thermodensity'")
            version = schema_version(connection)
            if version != manifest.database_schema:
                raise StorageError("DuckDB schema does not match backup manifest")
            expected, external, aliases = _snapshot_inputs(
                WorkspacePaths(payload, manifest.recorded_roots),
                _all_references(connection, version, payload),
                aliases=manifest.case_aliases,
            )
            actual = {entry.path: entry.sha256 for entry in manifest.files}
            for alias, name in manifest.case_aliases.items():
                relative_file(alias)
                if alias == name or alias in actual or alias.casefold() != name.casefold():
                    raise StorageError(f"Invalid case alias in backup manifest: {alias}")
            if aliases != manifest.case_aliases:
                raise StorageError("Case aliases do not match stored file references")
            if any(
                name not in actual or (hashes and hashes != {actual[name]})
                for name, hashes in expected.items()
            ):
                raise StorageError(
                    "Snapshot does not match a recorded DuckDB or SET file reference"
                )
            if external != manifest.external_files:
                raise StorageError("External file references do not match backup manifest")
        return manifest
    except (OSError, ValueError, duckdb.Error) as error:
        raise StorageError(f"Cannot verify backup at {snapshot}: {error}") from error


def external_status(reference: ExternalFile) -> str:
    path = Path(reference.path)
    try:
        if not path.is_absolute() or not path.is_file():
            return "missing"
        if reference.sha256 is None:
            return "unknown_checksum"
        return "verified" if file_sha256(path) == reference.sha256 else "checksum_mismatch"
    except OSError:
        return "unreadable"


def restore_backup(snapshot: Path, destination: Path) -> BackupManifest:
    """Restore to a new root, preserving recorded paths and evidence in the database."""
    snapshot = snapshot.expanduser().resolve()
    destination = _destination(destination)
    _disjoint(snapshot, destination)
    manifest = verify_backup(snapshot)
    with _publish_to(destination) as stage:
        payload = snapshot / _PAYLOAD
        source_files = [_regular_file(payload, entry.path) for entry in manifest.files]
        _ensure_space(source_files, stage)
        for entry, source in zip(manifest.files, source_files, strict=True):
            target = stage / entry.path
            target.parent.mkdir(parents=True, exist_ok=True)
            copy2(source, target)
        _verify_inventory(stage, manifest)
        for alias, name in manifest.case_aliases.items():
            target = stage / alias
            source = stage / name
            if not target.exists():
                _ensure_space([source], stage)
                target.parent.mkdir(parents=True, exist_ok=True)
                copy2(source, target)
                if file_sha256(source) != file_sha256(target):
                    raise StorageError(f"Case alias checksum mismatch: {alias}")
        (stage / RELOCATION_FILE).write_text(
            json.dumps({"version": 1, "previous_roots": manifest.recorded_roots}) + "\n",
            encoding="utf-8",
        )
        WorkspacePaths.open(stage)
        initialize_database(stage / _DATABASE)
    return manifest
