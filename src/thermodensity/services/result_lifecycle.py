"""Reversible result deletion. Scientific files and historical inputs are retained."""

from pathlib import Path
from typing import Any
from uuid import UUID

from thermodensity.data.database.schema import connect, transaction


class ResultLifecycleService:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path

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
                    f"SELECT 1 FROM {table} WHERE run_id=?", [run_id]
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
        with transaction(self.database_path) as connection:
            for run_id in run_ids:
                UUID(run_id)
                connection.execute(
                    "DELETE FROM result_trash WHERE kind=? AND run_id=?", [kind, run_id]
                )
        return {"restored": run_ids, "kind": kind}

    def list_trash(self) -> list[dict[str, Any]]:
        with connect(self.database_path) as connection:
            rows = connection.execute("""
                SELECT t.kind, t.run_id::VARCHAR, t.deleted_at,
                    CASE WHEN t.kind='orbit' THEN o.name ELSE m.model_name END
                FROM result_trash t LEFT JOIN orbit_runs o ON t.kind='orbit' AND t.run_id=o.run_id
                LEFT JOIN model_runs m ON t.kind='model' AND t.run_id=m.run_id
                ORDER BY t.deleted_at DESC
            """).fetchall()
        return [{"kind": r[0], "run_id": r[1], "deleted_at": r[2], "label": r[3]} for r in rows]
