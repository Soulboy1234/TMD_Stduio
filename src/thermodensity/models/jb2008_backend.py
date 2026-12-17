"""Discovery and integrity checks for the isolated pyatmos 1.2.7 interface."""

from hashlib import sha256
from importlib import util
from importlib.machinery import PathFinder
from importlib.metadata import Distribution, PackageNotFoundError, distribution
from pathlib import Path

from thermodensity.core.exceptions import ModelError

REPAIR = "请按项目锁文件恢复依赖并重启应用。"
# These two empty initializers, Const and the kernel are the entire relative
# import tree. Re-audit this list and the reference cases before any upgrade.
_EMPTY = "2a564e5e7847ed3c041eec93a29ca1969c565f206c84b21285ca4d2cfb3a1bed"
FILES = {
    "utils/__init__.py": _EMPTY,
    "jb2008/__init__.py": _EMPTY,
    "utils/Const.py": "1d9b7c67fccb3bf49091b55ccef3e69be7c037ca8ab53a54e55bb23767ea2923",
    "jb2008/JB2008_subfunc.py": "8c51440ceb0fc8ec5ca97108ac75baafec17ccee7dc98b34ef975db641b1f816",
}


def _root(package: Distribution) -> Path:
    if package.version != "1.2.7":
        raise ModelError(f"尚未核验 pyatmos {package.version} 的 JB2008 接口。{REPAIR}")
    for dependency in ("numba", "llvmlite"):
        if util.find_spec(dependency) is None:
            raise ModelError(f"pyatmos 缺少 {dependency}。{REPAIR}")
    spec = util.find_spec("pyatmos")
    if spec is None or not spec.origin:
        raise ModelError(f"未找到 pyatmos 模块。{REPAIR}")
    root = Path(str(package.locate_file("pyatmos")))
    if Path(spec.origin).resolve() != (root / "__init__.py").resolve():
        raise ModelError(f"pyatmos 模块与安装目录不一致。{REPAIR}")
    return root


def backend_status() -> tuple[str | None, str | None]:
    """Do not execute any backend or import parent packages during discovery."""
    try:
        package = distribution("pyatmos")
    except PackageNotFoundError:
        return None, f"未找到 pyatmos 安装元数据。{REPAIR}"
    try:
        verified_root(package)
    except ModelError as error:
        return package.version, str(error)
    return package.version, None


def verified_root(package: Distribution | None = None) -> Path:
    """Reject unexpected files and shadowing extensions before importing either child."""
    try:
        root = _root(package if package is not None else distribution("pyatmos"))
        for name, expected in FILES.items():
            path = root / name
            is_package = path.name == "__init__.py"
            search = root if is_package else path.parent
            spec = PathFinder.find_spec(
                path.parent.name if is_package else path.stem, [str(search)]
            )
            if (
                spec is None
                or spec.origin != str(path)
                or path.resolve() != root.resolve() / name
                or sha256(path.read_bytes()).hexdigest() != expected
            ):
                raise ModelError(f"pyatmos 文件路径或指纹不符（{name}）。{REPAIR}")
        return root
    except (PackageNotFoundError, OSError, ValueError, RuntimeError) as error:
        raise ModelError(f"无法读取 pyatmos 的 JB2008 文件。{REPAIR}") from error
