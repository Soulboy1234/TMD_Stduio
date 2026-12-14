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
from thermodensity.data.database.schema import connect, transaction
from thermodensity.data.repositories.orbit_runs import OrbitRunRepository
from thermodensity.services.orbit_store import OrbitStore


class ResultPurger:
    def __init__(self, database: Path) -> None:
        self.database = database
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
                with connect(self.database) as connection:
                    committed = all(
                        connection.execute(
                            "SELECT 1 FROM result_purges WHERE kind=? AND run_id=?", [kind, run_id]
                        ).fetchone()
                        is not None
                        for kind, run_id in plan["selection"]
                    )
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
                for candidate in (store.directory(run_id), self.root / "exports/orbits" / run_id):
                    checked = self.local(str(candidate))
                    if checked is not None and checked.exists():
                        chosen.add(checked)
            return chosen, external
        with connect(self.database) as connection:
            rows = connection.execute(
                "SELECT run_id::VARCHAR, output_path FROM model_runs WHERE output_path IS NOT NULL "
                "UNION ALL SELECT run_id::VARCHAR, path FROM model_run_artifacts"
            ).fetchall()
            purged = {
                row[0]
                for row in connection.execute(
                    "SELECT run_id::VARCHAR FROM result_purges WHERE kind='model'"
                ).fetchall()
            }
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
                array = self.local(str(checked.with_suffix(".npy")))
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

    def purge(self, kind: str, ids: list[str], event: Event) -> dict[str, Any]:
        with workspace_lock(self.root):
            self.recover()
            self.check(event)
            with connect(self.database) as connection:
                for run_id in ids:
                    if not connection.execute(
                        "SELECT 1 FROM result_trash WHERE kind=? AND run_id=?", [kind, run_id]
                    ).fetchone():
                        raise ValueError("只能彻底删除回收站内的结果，请刷新列表")
            candidates, external = self.candidates(kind, ids, event)
            self.staging.mkdir(exist_ok=True)
            folder = self.staging / str(uuid4())
            folder.mkdir()
            plan: dict[str, Any] = {
                "selection": [[kind, run_id] for run_id in ids],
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
                with transaction(self.database) as connection:
                    for run_id in ids:
                        connection.execute(
                            "INSERT INTO result_purges VALUES (?, ?, current_timestamp)",
                            [kind, run_id],
                        )
                        if kind == "orbit":
                            connection.execute("DELETE FROM orbit_runs WHERE run_id=?", [run_id])
                        else:
                            connection.execute(
                                "DELETE FROM density_results WHERE run_id=?", [run_id]
                            )
                            connection.execute(
                                "DELETE FROM model_run_inputs WHERE run_id=?", [run_id]
                            )
                            connection.execute(
                                "DELETE FROM model_run_artifacts WHERE run_id=?", [run_id]
                            )
                            # DuckDB cannot delete FK parents after child deletion
                            # in the same transaction.
                            # Retain only the required index identity; clear replay/output payloads.
                            connection.execute(
                                "UPDATE model_runs SET status='purged', request=NULL, "
                                "calculation_metadata=NULL, input_hash=NULL, result_hash=NULL, "
                                "output_path=NULL, output_sha256=NULL, error_message=NULL, "
                                "output_availability='not_applicable', cache_key=NULL, "
                                "cached_from_run_id=NULL, model_name=NULL, package_version=NULL, "
                                "git_commit=NULL, driver_mode=NULL, provider_id=NULL, "
                                "provenance_status=NULL, started_at_utc=NULL, "
                                "runtime_seconds=NULL, "
                                "grid_resolution_deg=NULL, task_id=NULL, "
                                "output_missing_at_utc=NULL, output_missing_reason=NULL "
                                "WHERE run_id=?",
                                [run_id],
                            )
                        connection.execute(
                            "DELETE FROM result_trash WHERE kind=? AND run_id=?", [kind, run_id]
                        )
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
                "kind": kind,
                "run_ids": ids,
                "recoverable": False,
                "removed_paths": len(candidates),
                "warnings": warnings,
            }
