"""Small orbit run index; scientific arrays live in immutable per-run files."""

import json
from pathlib import Path
from typing import Any

from thermodensity.data.database.schema import connect, transaction


class OrbitRunRepository:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path

    def record(self, manifest: dict[str, Any]) -> None:
        with transaction(self.database_path) as connection:
            if connection.execute(
                "SELECT 1 FROM result_purges WHERE kind='orbit' AND run_id=?",
                [manifest["run_id"]],
            ).fetchone():
                return
            connection.execute(
                "INSERT INTO orbit_runs VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                [
                    manifest["run_id"],
                    manifest["name"],
                    manifest["status"],
                    manifest["created_at"],
                    manifest["epoch"],
                    manifest["actual_end"],
                    json.dumps(manifest, default=str),
                ],
            )

    def next_name(self) -> str:
        with connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT (SELECT count(*) FROM orbit_runs) + "
                "(SELECT count(*) FROM result_purges WHERE kind='orbit')"
            ).fetchone()
        assert row is not None
        return f"Run{int(row[0]) + 1}"

    def is_purged(self, run_id: str) -> bool:
        with connect(self.database_path) as connection:
            return (
                connection.execute(
                    "SELECT 1 FROM result_purges WHERE kind='orbit' AND run_id=?", [run_id]
                ).fetchone()
                is not None
            )

    def update_display(self, manifest: dict[str, Any]) -> None:
        with transaction(self.database_path) as connection:
            connection.execute(
                "UPDATE orbit_runs SET name=?, manifest=? WHERE run_id=?",
                [manifest["name"], json.dumps(manifest, default=str), manifest["run_id"]],
            )

    def list_runs(self, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        if not 1 <= limit <= 500 or offset < 0:
            raise ValueError("orbit history: invalid pagination")
        with connect(self.database_path) as connection:
            rows = connection.execute(
                "SELECT manifest FROM orbit_runs WHERE NOT EXISTS "
                "(SELECT 1 FROM result_trash t WHERE t.kind='orbit' "
                "AND t.run_id=orbit_runs.run_id) "
                "ORDER BY created_at DESC LIMIT ? OFFSET ?",
                [limit, offset],
            ).fetchall()
        return [json.loads(row[0]) for row in rows]
