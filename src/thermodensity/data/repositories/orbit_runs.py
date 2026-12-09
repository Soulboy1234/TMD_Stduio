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
