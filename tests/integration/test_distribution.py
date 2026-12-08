"""Exercise build inputs in a checkout with synthetic workstation files."""

import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path


def build(source: Path, destination: Path, *targets: str) -> None:
    subprocess.run(
        [sys.executable, "-m", "build", "--no-isolation", "--outdir", str(destination), *targets],
        cwd=source,
        check=True,
        capture_output=True,
        text=True,
    )


def test_tracked_text_has_no_workstation_paths() -> None:
    root = Path(__file__).resolve().parents[2]
    names = subprocess.check_output(["git", "ls-files", "-z"], cwd=root, text=False).split(b"\0")
    markers = (
        "/" + "Users/",
        "C:" + "\\Users\\",
        "Synology" + "Drive",
        "Work" + "Buddy",
    )
    found: list[str] = []
    for raw_name in names:
        if not raw_name:
            continue
        name = raw_name.decode()
        try:
            text = (root / name).read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if any(marker in text for marker in markers):
            found.append(name)

    assert found == []


def test_distribution_allowlist_and_revision(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    checkout = tmp_path / "checkout"
    subprocess.run(["git", "clone", "-q", "--local", str(root), str(checkout)], check=True)
    for file in ("pyproject.toml", "hatch_build.py"):
        (checkout / file).write_bytes((root / file).read_bytes())
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True)
    pollutants = (
        "appData/raw/SET.TXT",
        "appData/cache/result.npz",
        "appVersion/v0/ThermoDensityStudio-v0.tar.gz",
        "appVersion/v0/MANIFEST.json",
        "appVersion/v0/SHA256SUMS",
        "appVersion/v0/RESTORE.md",
        "appVersion/v0/extra-local-archive/launch.py",
        "data/db/local.duckdb",
        "cache/result.npz",
        "exports/density.csv",
        ".env",
        "ThermoDensity Studio.app/Contents/MacOS/launcher",
        "other-local-folder/observations.abc",
        "src/thermodensity/local-inputs/samples.npz",
    )
    for name in pollutants:
        path = checkout / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("synthetic build contamination", encoding="utf-8")

    direct = tmp_path / "direct"
    build(checkout, direct, "--sdist", "--wheel")
    with tarfile.open(next(direct.glob("*.tar.gz"))) as archive:
        members = {name.partition("/")[2] for name in archive.getnames()}
        assert not members.intersection(pollutants)
        assert all("appVersion" not in Path(name).parts for name in members)
        assert {"pyproject.toml", "hatch_build.py", "README.md"} <= members
        archive.extractall(tmp_path / "extracted", filter="data")
    extracted = next((tmp_path / "extracted").iterdir())
    rebuilt = tmp_path / "rebuilt"
    build(extracted, rebuilt, "--wheel")

    wheel_members = []
    for directory in (direct, rebuilt):
        with zipfile.ZipFile(next(directory.glob("*.whl"))) as archive:
            names = set(archive.namelist())
            assert not names.intersection(name.removeprefix("src/") for name in pollutants)
            assert all("appVersion" not in Path(name).parts for name in names)
            assert archive.read("thermodensity/_build_revision.txt").decode() == revision
            assert all(name.startswith("thermodensity/") or ".dist-info/" in name for name in names)
            wheel_members.append(names)
    assert wheel_members[0] == wheel_members[1]
