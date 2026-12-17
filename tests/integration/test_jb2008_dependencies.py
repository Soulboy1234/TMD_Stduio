"""JB2008 dependency discovery and failure isolation. Never import the native backend."""

import builtins
import os
from importlib import util
from importlib.metadata import PackageNotFoundError
from unittest.mock import Mock

import pytest

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import ModelError
from thermodensity.core.grid import GridRequest
from thermodensity.models import jb2008, jb2008_backend
from thermodensity.models.base import ModelStatus
from thermodensity.services import simulation_service
from thermodensity.services.model_service import ModelService


def hide_module(monkeypatch, missing):
    find_spec = util.find_spec

    def discover(name, package=None):
        return None if name == missing else find_spec(name, package)

    monkeypatch.setattr(util, "find_spec", discover)


@pytest.mark.parametrize(
    "missing", ["kernel", "pyatmos", "distribution", "candidate", "numba", "llvmlite"]
)
def test_missing_dependency_blocks_only_jb_before_io(tmp_path, monkeypatch, missing):
    if missing == "distribution":

        def absent(name):
            raise PackageNotFoundError(name)

        monkeypatch.setattr(jb2008_backend, "distribution", absent)
    elif missing == "kernel":
        monkeypatch.setitem(jb2008_backend.FILES, "jb2008/absent.py", "missing")
    elif missing == "candidate":
        monkeypatch.setattr(jb2008_backend, "distribution", lambda name: Mock(version="candidate"))
    else:
        hide_module(monkeypatch, missing)
    models = ModelService.from_settings(AppSettings(data_root=tmp_path))
    try:
        metadata = {m.model_id: m for m in models.registry.metadata()}
        assert metadata["nrlmsis21"].status == ModelStatus.EXPERIMENTAL
        blocked = metadata["jb2008"]
        assert blocked.status == ModelStatus.UNAVAILABLE
        reason = missing if missing in ("numba", "llvmlite") else "pyatmos"
        assert reason in blocked.validation_status and "锁" in blocked.validation_status
        assert not blocked.orbit_supported and reason in blocked.orbit_disabled_reason
        assert not blocked.native_automatic_supported
        assert (blocked.package_version is None) == (missing == "distribution")
        grid = GridRequest("jb2008", "2025-01-01T00:00:00Z", 400)
        fetch = Mock(side_effect=AssertionError("unexpected driver resolution"))
        monkeypatch.setattr(models.resolver, "resolve", fetch)
        with pytest.raises(ModelError, match=reason):
            models.prepare(grid.point_request())
        # Dependency versions for the grid cache must not be read before validation.
        monkeypatch.setattr(simulation_service, "version", Mock(side_effect=AssertionError))
        grids = simulation_service.SimulationService(models, tmp_path)
        with pytest.raises(ModelError, match=reason) as error:
            grids.run([grid])
        fetch.assert_not_called()
        assert models.history.get(error.value.run_id)["status"] == "failed"
    finally:
        models.close()


def test_locked_dependency_probe_is_lazy(monkeypatch):
    original = builtins.__import__

    def guard(name, *args, **kwargs):
        assert name.split(".")[0] not in {"pyatmos", "pkg_resources", "numba", "llvmlite"}
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guard)
    meta = jb2008.Jb2008().get_metadata()
    assert meta.status == ModelStatus.EXPERIMENTAL
    assert meta.orbit_supported and meta.native_automatic_supported
    assert meta.package_version == "1.2.7"
    assert meta.validation_status == "Orekit point and SET grid references checked"


def test_unreviewed_version_is_not_given_the_pinned_release_status(monkeypatch):
    hide_module(monkeypatch, "pkg_resources")
    monkeypatch.setattr(jb2008_backend, "distribution", lambda name: Mock(version="candidate"))
    meta = jb2008.Jb2008().get_metadata()
    assert meta.status == ModelStatus.UNAVAILABLE
    assert "candidate" in meta.validation_status and "pkg_resources" not in meta.validation_status


@pytest.mark.parametrize("prior", [None, "custom"])
def test_failed_import_preserves_cause_and_iers_setting(monkeypatch, prior):
    if prior is None:
        monkeypatch.delenv("ENABLE_IERS_LOAD", raising=False)
    else:
        monkeypatch.setenv("ENABLE_IERS_LOAD", prior)
    failure = ImportError("cannot import jit", name="numba")

    def fail(name, package):
        assert name.startswith("._pyatmos127.")
        assert os.environ.get("ENABLE_IERS_LOAD") == prior
        raise failure

    monkeypatch.setattr(jb2008, "import_module", fail)
    jb2008._load_kernel.cache_clear()
    with pytest.raises(ModelError, match="numba") as error:
        jb2008._load_kernel()
    assert error.value.__cause__ is failure
    assert os.environ.get("ENABLE_IERS_LOAD") == prior
    assert jb2008._load_kernel.cache_info().currsize == 0
