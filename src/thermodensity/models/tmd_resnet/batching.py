"""Select a replayable TMD inference batch once per simulation."""

import logging
import platform
import re
import subprocess
import sys

DEFAULT_ROWS = 32_768
ROW_LIMITS = (4096, 8192, 16384, DEFAULT_ROWS, 61440, 122880)
# Planning allowance, not a bound on TensorFlow's allocator or on total process memory.
_BYTES_PER_ROW = 96 * 1024
_RESERVE = 2 * 1024**3


def available_bytes(snapshot: str) -> int:
    """Estimate reclaimable unified memory without counting wired or compressed pages."""
    size = re.search(r"page size of (\d+) bytes", snapshot)
    free = re.search(r"^Pages free:\s*(\d+)", snapshot, re.MULTILINE)
    inactive = re.search(r"^Pages inactive:\s*(\d+)", snapshot, re.MULTILINE)
    if not size or not free or not inactive:
        raise ValueError("Unexpected vm_stat output")
    return int(size[1]) * (int(free[1]) + int(inactive[1]))


def memory_snapshot() -> tuple[int, int] | None:
    if sys.platform != "darwin" or platform.machine() != "arm64":
        return None
    try:
        pressure = subprocess.check_output(
            ["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
            timeout=1,
            stderr=subprocess.DEVNULL,
        )
        stats = subprocess.check_output(
            ["/usr/bin/vm_stat"],
            text=True,
            timeout=1,
            stderr=subprocess.DEVNULL,
        )
        return available_bytes(stats), int(pressure)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        logging.getLogger(__name__).warning("TMD memory probe unavailable: %s", error)
        return None


def row_budget(available: int, pressure: int) -> int:
    # macOS DISPATCH_MEMORYPRESSURE_NORMAL / WARN / CRITICAL = 1 / 2 / 4.
    rows = (available - _RESERVE) // (4 * _BYTES_PER_ROW)
    if pressure != 1:
        rows = min(rows, 8192 if pressure == 2 else 4096)
    return max((limit for limit in ROW_LIMITS if limit <= rows), default=ROW_LIMITS[0])


def choose_rows(points: int, members: int, fixed: str | None) -> int:
    if fixed is not None:
        if fixed not in tuple(map(str, ROW_LIMITS)):
            raise ValueError("Unsupported TMD batch_rows")
        return int(fixed)
    if points * members <= ROW_LIMITS[0]:
        return DEFAULT_ROWS
    snapshot = memory_snapshot()
    if snapshot is None:
        return DEFAULT_ROWS
    limit = row_budget(*snapshot)

    # Do not enlarge batches if the smaller tier needs the same number of passes.
    def calls(rows: int) -> int:
        count = rows // members
        return (points + count - 1) // count

    return next(
        rows
        for rows in ROW_LIMITS
        if rows >= min(limit, DEFAULT_ROWS) and calls(rows) == calls(limit)
    )
