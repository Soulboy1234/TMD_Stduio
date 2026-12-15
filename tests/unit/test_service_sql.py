"""Exercise the offline SQL boundary gate against real source and synthetic violations."""

import subprocess
import sys
from pathlib import Path

CHECK = Path(__file__).resolve().parents[2] / "scripts/quality/check_service_sql.py"


def run_check(*paths):
    return subprocess.run([sys.executable, CHECK, *paths], capture_output=True, text=True)


def test_services_and_web_use_repositories():
    result = run_check()
    assert result.returncode == 0, result.stderr


def test_sql_gate_detects_aliases_and_limits_backup_exceptions(tmp_path):
    services, web = tmp_path / "services", tmp_path / "web"
    services.mkdir()
    web.mkdir()
    (services / "backup_service.py").write_text(
        'connection.execute("CHECKPOINT")\n'
        "connection.execute(\"SET schema = 'thermodensity'\")\n"
        'connection.execute("CHECKPOINT; DELETE FROM model_runs")\n',
        encoding="utf-8",
    )
    (services / "other.py").write_text(
        "from duckdb import query as issue\n"
        'issue("WITH items AS (SELECT 1) SELECT * FROM items")\n'
        "send = cursor.executemany\n"
        "send(sql_template, rows)\n"
        'conn.execute(f"UPDATE {table} SET x=?")\n'
        'conn.execute("CHECKPOINT")\n'
        "self.repository.query(window, **filters)\n",
        encoding="utf-8",
    )
    (web / "routes.py").write_text(
        "import duckdb as database\n"
        'database.sql("INSERT INTO x SELECT 1")\n'
        'cursor.query("DROP TABLE x")\n'
        "from pandas import read_sql_query as read\n"
        "read(statement, database)\n"
        "invoke: Callable = cursor.execute\n"
        'invoke("ALTER TABLE x ADD COLUMN y FLOAT")\n',
        encoding="utf-8",
    )
    result = run_check(tmp_path)
    assert result.returncode == 1
    assert {line.split(": ", 1)[0] for line in result.stderr.splitlines()} == {
        "services/backup_service.py:3",
        "services/other.py:2",
        "services/other.py:4",
        "services/other.py:5",
        "services/other.py:6",
        "web/routes.py:2",
        "web/routes.py:3",
        "web/routes.py:5",
        "web/routes.py:7",
    }


def test_sql_gate_rejects_missing_source(tmp_path):
    assert run_check(tmp_path).returncode != 0
