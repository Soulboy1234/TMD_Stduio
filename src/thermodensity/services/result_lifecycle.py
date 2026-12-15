"""Recoverable result trash and explicit, confirmed permanent result cleanup."""

from pathlib import Path
from threading import Event
from typing import Any
from uuid import UUID

from thermodensity.data.repositories.result_lifecycle import ResultLifecycleRepository
from thermodensity.services.result_purge import ResultPurger


class ResultLifecycleService:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        self.repository = ResultLifecycleRepository(database_path)
        ResultPurger(database_path).recover()

    def purge(self, kind: str, run_ids: list[str], cancelled: Event) -> dict[str, Any]:
        """Preserve the single-kind request limit and response for existing clients."""
        if len(run_ids) > 100:
            raise ValueError("彻底删除选择无效")
        result = self.purge_selection({kind: run_ids}, cancelled)
        return {**result, "kind": kind, "run_ids": run_ids}

    def purge_selection(self, selection: dict[str, list[str]], cancelled: Event) -> dict[str, Any]:
        """Validate all explicitly selected IDs before staging files of either kind."""
        if not isinstance(selection, dict) or not selection:
            raise ValueError("彻底删除选择无效")
        for kind, ids in selection.items():
            if (
                kind not in {"model", "orbit"}
                or not isinstance(ids, list)
                or not ids
                or not all(isinstance(key, str) for key in ids)
                or len(set(ids)) != len(ids)
            ):
                raise ValueError("彻底删除选择无效")
            for run_id in ids:
                if str(UUID(run_id)) != run_id:
                    raise ValueError("结果 ID 无效")
        return ResultPurger(self.database_path).purge(selection, cancelled)

    def trash(self, kind: str, run_ids: list[str]) -> dict[str, Any]:
        if (
            kind not in {"model", "orbit"}
            or not 1 <= len(run_ids) <= 100
            or len(set(run_ids)) != len(run_ids)
        ):
            raise ValueError("删除类型或结果选择无效")
        for run_id in run_ids:
            if str(UUID(run_id)) != run_id:
                raise ValueError("结果 ID 无效")
        self.repository.trash(kind, run_ids)
        return {"kind": kind, "run_ids": run_ids, "recoverable": True}

    def restore(self, kind: str, run_ids: list[str]) -> dict[str, Any]:
        if kind not in {"model", "orbit"} or not 1 <= len(run_ids) <= 100:
            raise ValueError("恢复选择无效")
        ordered: dict[str, None] = {}
        duplicates: list[str] = []
        for raw in run_ids:
            run_id = str(UUID(raw))
            if run_id in ordered:
                duplicates.append(run_id)
            ordered[run_id] = None
        ids = list(ordered)
        existing, changed = self.repository.restore(kind, ids)
        return {
            "kind": kind,
            "restored": [key for key in ids if key in changed],
            "already_active": [key for key in ids if key in existing and key not in changed],
            "not_found": [key for key in ids if key not in existing],
            "duplicates": duplicates,
        }

    def list_trash(self) -> list[dict[str, Any]]:
        return self.repository.list_trash()
