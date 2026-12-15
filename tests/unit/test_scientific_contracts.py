"""Synthetic grids, invalid quality evidence and workspace isolation."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import numpy as np
import pytest

from thermodensity.compute.cache import GridCache
from thermodensity.compute.comparison import (
    compare_density,
    compare_perturbations,
    perturbation_summary,
    require_aligned,
)
from thermodensity.compute.grid_runner import assemble_field, run_grid
from thermodensity.core import config
from thermodensity.core.exceptions import ModelError, StorageError
from thermodensity.core.grid import GlobalGrid, GridRequest
from thermodensity.core.logging import WorkspaceLogging
from thermodensity.core.result import encode_json
from thermodensity.core.schemas import (
    DensityField,
    DriverMode,
    ProvenanceStatus,
    SourceRecord,
    utc_array,
)
from thermodensity.core.workspace_lock import workspace_lock
from thermodensity.core.workspace_paths import RELOCATION_FILE, WorkspacePaths, relative_file
from thermodensity.models.base import ResolvedDrivers

TIME = "2025-01-01T00:00:00Z"
GRID = GridRequest("synthetic", TIME, 400, GlobalGrid(5), chunk_size=8)
DRIVERS = ResolvedDrivers({}, DriverMode.MANUAL, "synthetic", (), ProvenanceStatus.UNKNOWN)


@pytest.mark.parametrize("op", [compare_density, compare_perturbations, perturbation_summary])
def test_comparison_refuses_implicit_broadcast(op):
    with pytest.raises(ValueError, match="shape"):
        op(np.ones((2, 1)), np.ones(2))


def test_units_and_time_inputs():
    with pytest.raises(ValueError, match="SI density"):
        field = SimpleNamespace(request=GRID.point_request(), density_unit="g cm-3")
        require_aligned(field, field)
    with pytest.raises(ValueError, match="scalar UTC"):
        GridRequest("synthetic", TIME, [400, 450])
    for stamp in [np.datetime64("12000-01-01", "us"), 123, False]:
        with pytest.raises(ValueError, match="UTC"):
            utc_array(stamp)
    for size in (0, -1, True, 1.5):
        with pytest.raises(ValueError, match="chunk_size"):
            GridRequest("synthetic", TIME, 400, chunk_size=size)
    with pytest.raises(TypeError, match="Cannot serialize"):
        encode_json({"bad": object()})


@pytest.mark.parametrize(
    "flag,status",
    [
        ("not_predicted", {"prediction_status": "predicted"}),
        ("predicted", {"prediction_status": "not_predicted"}),
        ("not_interpolated", {"interpolation_status": "filled"}),
        ("interpolated", {"interpolation_status": "none"}),
    ],
)
def test_contradictory_provenance(flag, status):
    with pytest.raises(ValueError, match="conflicts"):
        SourceRecord("synthetic", "test", quality_flags=(flag,), **status).quality_conditions()


@pytest.mark.parametrize("failure", ["version", "output"])
def test_inconsistent_grid_block_is_rejected(failure):
    def block(req, drivers, *, point_offset):
        version = "2" if point_offset and failure == "version" else "1"
        temperature = np.full(req.shape, 500.0) if point_offset and failure == "output" else None
        return DensityField(req, version, np.full(req.shape, 1e-12), temperature)

    adapter = SimpleNamespace(
        get_metadata=lambda: SimpleNamespace(model_version="1"), calculate_grid_block=block
    )
    with pytest.raises(
        ModelError, match="inconsistent grid block" if failure == "version" else "outputs changed"
    ):
        run_grid(GRID, adapter, DRIVERS)


def test_grid_cache_rejects_foreign_paths_wrong_identity_and_tampered_temperature(tmp_path, caplog):
    cache = GridCache(tmp_path)
    field = assemble_field(
        GRID,
        "1",
        {
            "density": np.full(GRID.grid.shape, 1e-12),
            "exospheric_temperature": np.full(GRID.grid.shape, 800.0),
        },
        DRIVERS,
    )
    owner = str(uuid4())
    item = cache.publish("key", owner, field, lambda: None)

    def read(key, path):
        return cache.load(key, GRID, "1", DRIVERS, owner, path)

    np.testing.assert_array_equal(read("key", item.path).field.exospheric_temperature_k, 800)
    assert read("other", item.path) is None and "identity" in caplog.text
    assert read("key", tmp_path.parent / "foreign.npz") is None and "outside" in caplog.text
    with np.load(item.path, allow_pickle=False) as archive:
        arrays = dict(archive)
    arrays["field_exospheric_temperature"][0, 0] += 1
    np.savez_compressed(item.path, **arrays)
    assert read("key", item.path) is None and "checksum" in caplog.text


@pytest.mark.parametrize("path", ["../data", "/tmp/data", "a//b", "a:b", "a\\b", "a\0b", ""])
def test_invalid_relative_file(path):
    with pytest.raises(StorageError, match="relative"):
        relative_file(path)


def test_cross_platform_relocation(tmp_path):
    marker = tmp_path / RELOCATION_FILE
    for version, previous in [(2, []), (1, ["local"]), (1, "bad")]:
        marker.write_text(json.dumps(dict(version=version, previous_roots=previous)))
        with pytest.raises(StorageError, match="relocation"):
            WorkspacePaths.open(tmp_path)
    marker.write_text(json.dumps(dict(version=1, previous_roots=["C:/old"])))
    paths = WorkspacePaths.open(tmp_path)
    assert paths.relative("C:/old/result/file").as_posix() == "result/file"
    assert paths.relative("C:/other/file") is None


def test_workspace_waits_until_other_thread_exits(tmp_path):
    waiting = Event()

    def claim():
        with workspace_lock(tmp_path, waiting=waiting.set) as owned:
            return owned

    with ThreadPoolExecutor(max_workers=1) as pool:
        with workspace_lock(tmp_path):
            future = pool.submit(claim)
            assert waiting.wait(5) and not future.done()
        assert future.result(timeout=5)
    with (
        pytest.raises(StorageError, match="open data root lock"),
        workspace_lock(tmp_path / ".thermodensity.lock"),
    ):
        pytest.fail("file accepted as root")


def test_windows_lock_uses_nonblocking_first_byte(tmp_path, monkeypatch):
    locking = Mock()
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "msvcrt", SimpleNamespace(locking=locking, LK_NBLCK=2))
    with workspace_lock(tmp_path):
        assert locking.call_args.args[1:] == (2, 1)
    locking.side_effect = OSError("busy")
    with pytest.raises(StorageError, match="busy"), workspace_lock(tmp_path):
        pytest.fail("lock refused")


def test_configuration_error_and_repeated_log_close(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "AppSettings", Mock(side_effect=OSError("unavailable")))
    with pytest.raises(config.ConfigurationError, match="DATA_ROOT"):
        config.load_settings()
    lease = WorkspaceLogging(tmp_path)
    lease.close()
    lease.close()
    assert lease._closed
