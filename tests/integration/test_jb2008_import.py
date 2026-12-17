"""Exercise the locked import layout with synthetic Python files, never the model."""

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from importlib import machinery, util
from types import SimpleNamespace

import pytest

from thermodensity.core.exceptions import ModelError
from thermodensity.models import jb2008
from thermodensity.models.base import ModelStatus

PRIVATE = "thermodensity.models._pyatmos127"


def test_missing_pkg_resources_does_not_disable_jb(monkeypatch):
    lookup = util.find_spec

    def discover(name, package=None):
        return None if name == "pkg_resources" else lookup(name, package)

    monkeypatch.setattr(util, "find_spec", discover)
    meta = jb2008.Jb2008().get_metadata()
    assert meta.status == ModelStatus.EXPERIMENTAL
    assert meta.orbit_supported and meta.native_automatic_supported
    assert meta.package_version == "1.2.7"


@pytest.fixture
def layout(monkeypatch, tmp_path):
    from thermodensity.models import jb2008_backend as backend

    root = tmp_path / "pyatmos"
    files = {
        "jb2008/__init__.py": "",
        "utils/__init__.py": "",
        "utils/Const.py": "value = 17",
        "jb2008/JB2008_subfunc.py": "from ..utils import Const\ndef JB2008(): return Const.value",
    }
    assert set(files) == set(backend.FILES)
    for relative, code in files.items():
        file = root / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(code)
    (root / "__init__.py").write_text("raise AssertionError('must not initialize pyatmos')")
    monkeypatch.setattr(
        backend, "FILES", {k: sha256(v.encode()).hexdigest() for k, v in files.items()}
    )
    monkeypatch.setattr(
        backend,
        "distribution",
        lambda name: SimpleNamespace(locate_file=lambda rel: tmp_path / rel, version="1.2.7"),
    )
    monkeypatch.setattr(
        util, "find_spec", lambda name: SimpleNamespace(origin=str(root / "__init__.py"))
    )
    jb2008._load_kernel.cache_clear()
    assert not any(key.startswith(PRIVATE) for key in sys.modules)
    try:
        yield root
    finally:
        jb2008._load_kernel.cache_clear()
        for name in tuple(sys.modules):
            if name == PRIVATE or name.startswith(PRIVATE + "."):
                del sys.modules[name]
        import thermodensity.models as models

        vars(models).pop("_pyatmos127", None)


def test_isolated_relative_import_and_concurrent_first_use(layout):
    before = set(sys.modules)
    iers = os.environ.get("ENABLE_IERS_LOAD")
    with ThreadPoolExecutor(max_workers=2) as pool:
        kernels = list(pool.map(lambda _: jb2008._load_kernel(), range(4)))
    assert all(k is kernels[0] and k() == 17 for k in kernels)
    assert os.environ.get("ENABLE_IERS_LOAD") == iers
    assert not any(
        name.split(".")[0] in {"pyatmos", "pkg_resources"} for name in set(sys.modules) - before
    )


@pytest.mark.parametrize(
    "target",
    ["utils/Const.py", "jb2008/JB2008_subfunc.py", "utils/__init__.py", "jb2008/__init__.py"],
)
def test_different_or_missing_file_rejected_before_import(layout, target):
    path = layout / target
    original = path.read_bytes()
    path.write_text("raise AssertionError('unexpected execution')")
    assert jb2008.Jb2008().get_metadata().status == ModelStatus.UNAVAILABLE
    with pytest.raises(ModelError, match="指纹"):
        jb2008._load_kernel()
    assert PRIVATE not in sys.modules
    path.unlink()
    with pytest.raises(ModelError, match="锁文件"):
        jb2008._load_kernel()
    assert jb2008._load_kernel.cache_info().currsize == 0
    path.write_bytes(original)
    assert jb2008._load_kernel()() == 17


def test_shadowing_package_is_not_executed(layout, monkeypatch):
    monkeypatch.setattr(
        util, "find_spec", lambda name: SimpleNamespace(origin=str(layout.parent / "shadow.py"))
    )
    meta = jb2008.Jb2008().get_metadata()
    assert meta.status == ModelStatus.UNAVAILABLE and "目录不一致" in meta.validation_status
    assert PRIVATE not in sys.modules


def test_locked_files_match_distribution_without_loading_it():
    from thermodensity.models.jb2008_backend import verified_root

    before = set(sys.modules)
    assert verified_root().name == "pyatmos"
    assert not any(name.startswith(("pyatmos", PRIVATE)) for name in set(sys.modules) - before)


def test_shadowing_extension_does_not_take_precedence(layout):
    path = layout / "utils" / ("Const" + machinery.EXTENSION_SUFFIXES[0])
    path.write_bytes(b"synthetic marker only")
    with pytest.raises(ModelError, match="指纹"):
        jb2008._load_kernel()
    assert PRIVATE not in sys.modules
