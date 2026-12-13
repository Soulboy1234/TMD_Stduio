"""Offline Apple Silicon memory snapshots and row budgets."""

import pytest

from thermodensity.models.tmd_resnet import batching

GIB = 1024**3


def test_vm_stat_estimates_reclaimable_bytes():
    snapshot = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free: 100.
Pages active: 999.
Pages inactive: 300.
Pages speculative: 20.
Pages wired down: 900.
"""
    assert batching.available_bytes(snapshot) == 400 * 16384
    with pytest.raises(ValueError):
        batching.available_bytes("Pages free: 100.")


@pytest.mark.parametrize(
    ("available", "pressure", "expected"),
    [
        (1, 1, 4096),
        (6, 1, 8192),
        (14, 1, 32768),
        (30, 1, 61440),
        (60, 1, 122880),
        (60, 2, 8192),
        (60, 4, 4096),
    ],
)
def test_memory_tiers(available, pressure, expected):
    assert batching.row_budget(available * GIB, pressure) == expected


def test_replay_and_fallback(monkeypatch):
    monkeypatch.setattr(batching, "memory_snapshot", lambda: (30 * GIB, 1))
    assert batching.choose_rows(16384, 30, None) == 61440
    assert batching.choose_rows(1024, 30, None) == 32768
    assert batching.choose_rows(16384, 30, "32768") == 32768
    monkeypatch.setattr(batching, "memory_snapshot", lambda: None)
    assert batching.choose_rows(16384, 30, None) == 32768
    with pytest.raises(ValueError):
        batching.choose_rows(16384, 30, "-1")


def test_probe_failure(monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("unavailable")

    monkeypatch.setattr(batching.sys, "platform", "darwin")
    monkeypatch.setattr(batching.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(batching.subprocess, "check_output", fail)
    assert batching.memory_snapshot() is None
