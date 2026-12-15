"""Recoverable result trash and explicit, confirmed permanent result cleanup."""

from pathlib import Path
from threading import Event
from typing import Any
from uuid import UUID

from thermodensity.data.database.schema import connect, transaction
from thermodensity.services.result_purge import ResultPurger


class ResultLifecycleService:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        ResultPurger(database_path).recover()

    def purge(self, kind: str, run_ids: list[str], cancelled: Event) -> dict[str, Any]:
        if (
            kind not in {"model", "orbit"}
            or not 1 <= len(run_ids) <= 100
            or len(set(run_ids)) != len(run_ids)
        ):
            raise ValueError("彻底删除选择无效")
        for run_id in run_ids:
            if str(UUID(run_id)) != run_id:
                raise ValueError("结果 ID 无效")
        return ResultPurger(self.database_path).purge(kind, run_ids, cancelled)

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
        table = "model_runs" if kind == "model" else "orbit_runs"
        with transaction(self.database_path) as connection:
            for run_id in run_ids:
                if not connection.execute(
                    f"SELECT 1 FROM {table} WHERE run_id=? AND NOT EXISTS "
                    "(SELECT 1 FROM result_purges WHERE kind=? AND run_id=?)",
                    [run_id, kind, run_id],
                ).fetchone():
                    raise ValueError(f"结果不存在：{run_id}")
            for run_id in run_ids:
                connection.execute(
                    "INSERT INTO result_trash VALUES (?, ?, current_timestamp) "
                    "ON CONFLICT DO NOTHING",
                    [kind, run_id],
                )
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
        table = "model_runs" if kind == "model" else "orbit_runs"
        with transaction(self.database_path) as connection:
            if connection.execute(
                "SELECT 1 FROM result_purges WHERE kind=? AND run_id=ANY(?::UUID[])",
                [kind, ids],
            ).fetchone():
                raise ValueError("结果已彻底删除，无法恢复")
            existing = {
                row[0]
                for row in connection.execute(
                    f"SELECT run_id::VARCHAR FROM {table} WHERE run_id=ANY(?::UUID[])",
                    [ids],
                ).fetchall()
            }
            changed = {
                row[0]
                for row in connection.execute(
                    "DELETE FROM result_trash WHERE kind=? AND run_id=ANY(?::UUID[]) "
                    "RETURNING run_id::VARCHAR",
                    [kind, list(existing)],
                ).fetchall()
            }
        return {
            "kind": kind,
            "restored": [key for key in ids if key in changed],
            "already_active": [key for key in ids if key in existing and key not in changed],
            "not_found": [key for key in ids if key not in existing],
            "duplicates": duplicates,
        }

    def list_trash(self) -> list[dict[str, Any]]:
        with connect(self.database_path) as connection:
            rows = connection.execute("""
                SELECT t.kind, t.run_id::VARCHAR, t.deleted_at,
                    CASE WHEN t.kind='orbit'
                         THEN coalesce(json_extract_string(o.manifest, '$.storage_name'), o.name)
                         ELSE m.model_name END,
                    d.group_id, d.kind, json_extract_string(d.section_info, '$.axis')
                FROM result_trash t LEFT JOIN orbit_runs o ON t.kind='orbit' AND t.run_id=o.run_id
                LEFT JOIN model_runs m ON t.kind='model' AND t.run_id=m.run_id
                LEFT JOIN density_results d ON d.run_id=m.run_id
                ORDER BY t.deleted_at DESC, d.group_id, t.run_id
            """).fetchall()
        keys = ("kind", "run_id", "deleted_at", "label", "group_id", "result_kind", "axis")
        return [dict(zip(keys, row, strict=True)) for row in rows]
