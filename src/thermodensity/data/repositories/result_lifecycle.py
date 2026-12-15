"""DuckDB transactions and index lookups for recoverable and permanent result deletion."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from thermodensity.data.database.schema import connect, transaction


class ResultLifecycleRepository:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path

    def trash(self, kind: str, run_ids: list[str]) -> None:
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

    def restore(self, kind: str, ids: list[str]) -> tuple[set[str], set[str]]:
        """Return existing runs and the subset whose trash markers were actually removed."""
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
        return existing, changed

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

    def purge_committed(self, selection: Sequence[Sequence[str]]) -> bool:
        with connect(self.database_path) as connection:
            return all(
                connection.execute(
                    "SELECT 1 FROM result_purges WHERE kind=? AND run_id=?", [kind, run_id]
                ).fetchone()
                is not None
                for kind, run_id in selection
            )

    def model_file_references(self) -> tuple[list[tuple[str, str]], set[str]]:
        with connect(self.database_path) as connection:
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
        return rows, purged

    def require_trashed(self, selection: dict[str, list[str]]) -> None:
        with connect(self.database_path) as connection:
            for kind, ids in selection.items():
                count = connection.execute(
                    "SELECT count(*) FROM result_trash WHERE kind=? AND run_id=ANY(?::UUID[])",
                    [kind, ids],
                ).fetchone()
                if count is None or count[0] != len(ids):
                    raise ValueError("只能彻底删除回收站内的结果，请刷新列表")

    def commit_purge(self, selection: dict[str, list[str]]) -> None:
        """Commit both kinds together, rechecking the confirmed IDs inside the transaction."""
        with transaction(self.database_path) as connection:
            for kind, ids in selection.items():
                removed = connection.execute(
                    "DELETE FROM result_trash WHERE kind=? AND run_id=ANY(?::UUID[]) "
                    "RETURNING run_id",
                    [kind, ids],
                ).fetchall()
                if len(removed) != len(ids):
                    raise ValueError("只能彻底删除回收站内的结果，请刷新列表")
                connection.execute(
                    "INSERT INTO result_purges SELECT ?, unnest(?::UUID[]), current_timestamp",
                    [kind, ids],
                )
                if kind == "orbit":
                    connection.execute("DELETE FROM orbit_runs WHERE run_id=ANY(?::UUID[])", [ids])
                    continue
                for table in ("density_results", "model_run_inputs", "model_run_artifacts"):
                    connection.execute(f"DELETE FROM {table} WHERE run_id=ANY(?::UUID[])", [ids])
                # DuckDB cannot delete FK parents after child deletion in the same transaction.
                # Retain only the required index identity and clear replay/output payloads.
                connection.execute(
                    "UPDATE model_runs SET status='purged', request=NULL, "
                    "calculation_metadata=NULL, input_hash=NULL, result_hash=NULL, "
                    "output_path=NULL, output_sha256=NULL, error_message=NULL, "
                    "output_availability='not_applicable', cache_key=NULL, "
                    "cached_from_run_id=NULL, model_name=NULL, package_version=NULL, "
                    "git_commit=NULL, driver_mode=NULL, provider_id=NULL, "
                    "provenance_status=NULL, started_at_utc=NULL, "
                    "runtime_seconds=NULL, grid_resolution_deg=NULL, task_id=NULL, "
                    "output_missing_at_utc=NULL, output_missing_reason=NULL "
                    "WHERE run_id=ANY(?::UUID[])",
                    [ids],
                )
