"""Report direct SQL calls in the service and web layers, without importing the app."""

import argparse
import ast
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "src/thermodensity"
SQL_METHODS = {
    "execute",
    "executemany",
    "executescript",
    "sql",
    "query",
    "query_df",
    "from_query",
    "read_sql",
    "read_sql_table",
    "read_sql_query",
}
BACKUP_OPERATIONS = {"CHECKPOINT", "SET schema = 'thermodensity'"}


def sql_method(expr: ast.expr, aliases: dict[str, str]) -> str | None:
    if isinstance(expr, ast.Attribute) and expr.attr in SQL_METHODS:
        return expr.attr
    if isinstance(expr, ast.Name):
        return aliases.get(expr.id)
    return None


def allowed(path: str, call: ast.Call) -> bool:
    func = call.func
    if not isinstance(func, ast.Attribute):
        return False
    # DataService delegates a typed time window to ObservationRepository.
    if func.attr == "query" and isinstance(func.value, ast.Attribute):
        return (
            func.value.attr == "repository"
            and bool(call.args)
            and isinstance(call.args[0], ast.Name)
        )
    return (
        path == "services/backup_service.py"
        and func.attr == "execute"
        and len(call.args) == 1
        and not call.keywords
        and isinstance(call.args[0], ast.Constant)
        and call.args[0].value in BACKUP_OPERATIONS
    )


def violations(source: Path, path: Path) -> list[str]:
    label = path.relative_to(source).as_posix()
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=label)
    aliases: dict[str, str] = {}
    errors = []
    # Inspect the execution API itself, so dynamic SQL, CTEs and f-strings are covered.
    for node in sorted(ast.walk(tree), key=lambda item: getattr(item, "lineno", 0)):
        if isinstance(node, ast.ImportFrom):
            for item in node.names:
                if item.name in SQL_METHODS:
                    aliases[item.asname or item.name] = item.name
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            if method := sql_method(node.value, aliases):
                for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                    if isinstance(target, ast.Name):
                        aliases[target.id] = method
        elif isinstance(node, ast.Call):
            method = sql_method(node.func, aliases)
            if method and not allowed(label, node):
                errors.append(
                    f"{label}:{node.lineno}: direct SQL via {method} belongs in Repository"
                )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, default=SOURCE)
    source = parser.parse_args().source
    errors = []
    for layer in ("services", "web"):
        files = sorted((source / layer).rglob("*.py"))
        if not files:
            parser.error(f"No Python sources under {source / layer}")
        for path in files:
            errors.extend(violations(source, path))
    for message in errors:
        print(message, file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
