"""Purge only selected trashed results, with transactional staging and crash recovery."""

import json
import shutil
from pathlib import Path
from threading import Event
from typing import Any
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.core.files import atomic_output
from thermodensity.core.workspace_lock import database_root, workspace_lock
from thermodensity.core.workspace_paths import WorkspacePaths, relative_file
from thermodensity.data.repositories.orbit_runs import OrbitRunRepository
from thermodensity.data.repositories.result_lifecycle import ResultLifecycleRepository
from thermodensity.services.orbit_store import OrbitStore
from thermodensity.services.perturbation_store import perturbation_array


class ResultPurger:
    def __init__(self, database: Path) -> None:
        self.database = database
        self.repository = ResultLifecycleRepository(database)
        self.root = database_root(database)
        self.staging = self.root / ".result-purge"
        self.paths = WorkspacePaths.open(self.root)
        self.unidentified_archives = 0

    def check(self, event: Event) -> None:
        if event.is_set():
            raise SimulationCancelled("彻底删除已取消，原结果保留")

    def local(self, value: str) -> Path | None:
        path = self.paths.local(value)
        if not path.is_absolute():
            path = self.root / path
        if not path.is_relative_to(self.root):
            return None
        relative = path.relative_to(self.root)
        if not relative.parts or relative.parts[0] not in {
            "orbits",
            "cache",
            "exports",
            "perturbations",
        }:
            return None
        if path.is_symlink() or any(p.is_symlink() for p in path.parents if p != self.root):
            raise ValueError("彻底删除拒绝符号链接路径")
        if not path.resolve().is_relative_to(self.root.resolve()):
            raise ValueError("彻底删除路径不在当前数据根内")
        return path

    def recover(self) -> None:
        if not self.staging.exists():
            return
        if self.staging.is_symlink():
            raise ValueError("彻底删除暂存路径无效")
        with workspace_lock(self.root):
            for folder in self.staging.iterdir():
                if folder.is_symlink() or not folder.is_dir():
                    raise ValueError("彻底删除暂存记录无效")
                if not (folder / "plan.json").exists():
                    if any(p.name.isdecimal() for p in folder.iterdir()):
                        raise ValueError("彻底删除恢复清单缺失，保留暂存文件")
                    shutil.rmtree(folder)  # no moves can occur before the plan is published
                    continue
                if (folder / "plan.json").is_symlink():
                    raise ValueError("彻底删除恢复清单路径无效")
                plan = json.loads((folder / "plan.json").read_text("utf-8"))
                selection = plan.get("selection") if isinstance(plan, dict) else None
                if not isinstance(selection, list) or not selection:
                    raise ValueError("彻底删除恢复清单缺少选择，保留暂存文件")
                committed = self.repository.purge_committed(selection)
                if not committed:
                    self.rollback(folder, plan)
                else:
                    shutil.rmtree(folder)

    def rollback(self, folder: Path, plan: dict[str, Any]) -> None:
        for entry in reversed(plan["entries"]):
            source = self.local(str(relative_file(entry["source"])))
            slot = str(entry["slot"])
            if source is None or not slot.isdecimal():
                raise ValueError("彻底删除恢复路径无效")
            saved = folder / slot
            if saved.exists():
                if source.exists():
                    raise ValueError("彻底删除恢复目标已存在，保留暂存文件")
                source.parent.mkdir(parents=True, exist_ok=True)
                saved.rename(source)
        shutil.rmtree(folder)

    def candidates(self, kind: str, ids: list[str], event: Event) -> tuple[set[Path], int]:
        chosen: set[Path] = set()
        external = 0
        selected = set(ids)
        if kind == "orbit":
            store = OrbitStore(self.root / "orbits", OrbitRunRepository(self.database))
            for run_id in ids:
                self.check(event)
                for candidate in (store.directory(run_id), self.root / "exports/orbits" / run_id):
                    checked = self.local(str(candidate))
                    if checked is not None and checked.exists():
                        chosen.add(checked)
            return chosen, external
        rows, purged = self.repository.model_file_references()
        others: set[Path] = set()
        for run_id, value in rows:
            self.check(event)
            path = self.local(value)
            if path is None:
                external += int(run_id in selected)
            elif run_id in selected:
                if path.is_file():
                    chosen.add(path)
            else:
                others.add(path)
        chosen -= others  # shared scientific artifacts stay until their final reference is purged
        for manifest in (self.root / "perturbations").glob("*.json"):
            self.check(event)
            checked = self.local(str(manifest))
            if checked is None:
                continue
            data = json.loads(checked.read_text("utf-8"))
            if data.get("source_run_id") in selected:
                chosen.add(checked)
                # Pre-manifest artifacts used only a source ID and a fixed sibling.
                candidate = (
                    checked.with_suffix(".npy")
                    if set(data) == {"source_run_id"}
                    else perturbation_array(checked, data)
                )
                array = self.local(str(candidate))
                if array is not None and array.is_file():
                    chosen.add(array)
        for archive in (self.root / "exports/results").glob("*.zip"):
            self.check(event)
            checked = self.local(str(archive))
            if checked is None:
                continue
            try:
                with ZipFile(checked) as bundle:
                    owners = set()
                    for name in bundle.namelist():
                        if name.startswith("result-") and name.endswith(".json"):
                            if owner := json.loads(bundle.read(name)).get("run_id"):
                                owners.add(owner)
                    if owners & selected and not owners - selected - purged:
                        chosen.add(checked)
            except (BadZipFile, ValueError):
                self.unidentified_archives += 1
                continue  # an unidentifiable archive is never guessed to belong to this selection
        return chosen, external

    def purge(self, selection: dict[str, list[str]], event: Event) -> dict[str, Any]:
        with workspace_lock(self.root):
            self.recover()
            self.check(event)
            self.repository.require_trashed(selection)
            candidates: set[Path] = set()
            external = 0
            for kind, ids in selection.items():
                paths, skipped = self.candidates(kind, ids, event)
                candidates.update(paths)
                external += skipped
            self.staging.mkdir(exist_ok=True)
            folder = self.staging / str(uuid4())
            folder.mkdir()
            plan: dict[str, Any] = {
                "selection": [[kind, run_id] for kind, ids in selection.items() for run_id in ids],
                "entries": [
                    {"source": path.relative_to(self.root).as_posix(), "slot": str(i)}
                    for i, path in enumerate(sorted(candidates))
                ],
            }
            try:
                with atomic_output(folder / "plan.json") as temporary:
                    temporary.write_text(json.dumps(plan), "utf-8")
            except BaseException:
                shutil.rmtree(folder)
                raise
            try:
                for entry in plan["entries"]:
                    self.check(event)
                    (self.root / entry["source"]).rename(folder / entry["slot"])
                self.check(event)
                self.repository.commit_purge(selection)
            except BaseException:
                self.rollback(folder, plan)
                raise
            warnings = []
            try:
                shutil.rmtree(folder)
            except OSError:
                warnings.append("记录已彻底删除，磁盘暂存清理待下次打开工作区重试")
            if external:
                warnings.append(f"{external} 个根外或非结果目录引用未删除；仅清理当前工作区结果")
            if self.unidentified_archives:
                warnings.append(
                    f"{self.unidentified_archives} 个下载包损坏或无法辨识，未猜测归属删除"
                )
            return {
                "selection": selection,
                "recoverable": False,
                "removed_paths": len(candidates),
                "warnings": warnings,
            }
