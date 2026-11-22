"""Coordinate access to one local data root across threads and processes."""

import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Lock, RLock
from typing import BinaryIO
from weakref import WeakValueDictionary

from thermodensity.core.exceptions import StorageError


class _Gate:
    def __init__(self) -> None:
        self.lock = RLock()
        self.depth = 0


_gates: WeakValueDictionary[Path, _Gate] = WeakValueDictionary()
_gates_lock = Lock()


def database_root(database: Path) -> Path:
    parent = database.resolve().parent
    return parent.parent if parent.name == "db" else parent


def _claim(stream: BinaryIO, root: Path) -> None:
    try:
        if sys.platform == "win32":
            import msvcrt

            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        raise StorageError(
            f"Data root is busy or cannot be locked by this process: {root}. "
            "Wait for another ThermoDensity process using this root or select another data root."
        ) from error


@contextmanager
def workspace_lock(root: Path, *, waiting: Callable[[], None] | None = None) -> Iterator[bool]:
    """Serialize threads per root, rejecting a concurrent process on the same root."""
    root = root.resolve()
    with _gates_lock:
        gate = _gates.get(root)
        if gate is None:
            _gates[root] = gate = _Gate()
    while not gate.lock.acquire(timeout=0.1):
        if waiting is not None:
            waiting()
    try:
        if gate.depth:
            gate.depth += 1
            try:
                yield False
            finally:
                gate.depth -= 1
            return
        try:
            root.mkdir(parents=True, exist_ok=True)
            stream = (root / ".thermodensity.lock").open("a+b")
        except OSError as error:
            raise StorageError(f"Cannot open data root lock for {root}: {error}") from error
        with stream:
            _claim(stream, root)
            gate.depth = 1
            try:
                yield True
            finally:
                gate.depth = 0
    finally:
        gate.lock.release()
