"""Run the gate with controlled subprocess outcomes, never recursively run the suite."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def gate():
    spec = importlib.util.spec_from_file_location(
        "check_project", ROOT / "scripts/quality/check_project.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_offline_gate_covers_python_node_console_and_chrome(gate):
    fast = gate.commands(fast=True)
    full = gate.commands(fast=False)
    assert full[: len(fast)] == fast
    assert any("pre-commit" in command for command in fast)
    assert any("not native_model" in command for command in full)
    expected = {path.name for path in (ROOT / "tests/js").glob("*.cjs")} - {"view-fixtures.cjs"}
    assert {Path(cmd[1]).name for cmd in full if cmd[0] == "node"} == expected
    assert any(
        "scripts/acceptance/verify_web_console.py" in cmd and "--clean" in cmd for cmd in full
    )
    assert all("--data-root" not in cmd for cmd in full)


@pytest.mark.parametrize("failure", [0, 7, 127])
def test_offline_gate_writes_evidence_and_blocks_failure(gate, tmp_path, monkeypatch, failure):
    report = tmp_path / "report.json"
    passed = [sys.executable, "-c", "import os; assert 'SKIP' not in os.environ"]
    probe = [sys.executable, "-c", f"raise SystemExit({failure})"]
    if failure == 127:
        probe = [str(tmp_path / "missing-tool")]
    monkeypatch.setattr(gate, "commands", lambda fast: [probe, passed])
    monkeypatch.setenv("SKIP", "project-checks")
    assert gate.main(["--json", str(report)]) == int(bool(failure))
    result = json.loads(report.read_text())
    assert result["status"] == ("failed" if failure else "passed")
    assert len(result["checks"]) == (1 if failure else 2)
    assert result["checks"][0]["exit_code"] == failure
    assert len(result["head"]) in (40, 64)
    assert len(result["lock_sha256"]) == 64
    assert result["review"] is None and result["exclusions"]
    assert result["scope"] == "full"
    assert not any(check.get("skipped") for check in result["checks"])


def test_offline_gate_rejects_mixed_revisions(gate, tmp_path, monkeypatch):
    report = tmp_path / "report.json"
    snapshots = iter([{"head": "base"}, {"head": "changed"}])
    monkeypatch.setattr(gate, "revision", lambda: next(snapshots))
    monkeypatch.setattr(gate, "commands", lambda fast: [[sys.executable, "-c", "pass"]])
    assert gate.main(["--fast", "--json", str(report)]) != 0
    result = json.loads(report.read_text())
    assert result["status"] == "failed" and result["scope"] == "fast"
    assert result["head"] == "base" and result["end_revision"]["head"] == "changed"


def test_untracked_source_changes_fingerprint(gate, tmp_path, monkeypatch):
    def fake_git(command, *, cwd):
        assert cwd == tmp_path
        return {
            "status": b"?? scripts/probe.py\0",
            "ls-files": b"scripts/probe.py\0",
            "diff": b"",
            "rev-parse": b"a" * 40,
        }[command[1]]

    monkeypatch.setattr(gate, "ROOT", tmp_path)
    monkeypatch.setattr(gate.subprocess, "check_output", fake_git)
    (tmp_path / "uv.lock").write_text("synthetic", encoding="utf-8")
    (tmp_path / "scripts").mkdir()
    probe = tmp_path / "scripts/probe.py"
    probe.write_text("version = 1", encoding="utf-8")
    original = gate.revision()
    probe.write_text("version = 2", encoding="utf-8")
    assert gate.revision()["changes_sha256"] != original["changes_sha256"]


def test_gate_isolates_coverage_and_checks_local_sources(gate, tmp_path, monkeypatch):
    sentinel = tmp_path / "keep"
    sentinel.write_text("synthetic old report", encoding="utf-8")
    monkeypatch.setenv("COVERAGE_FILE", str(sentinel))
    monkeypatch.setenv("PYTHONOPTIMIZE", "1")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    check = """import os, sys
from pathlib import Path
if Path(os.environ["COVERAGE_FILE"]) == Path(sys.argv[1]): sys.exit(11)
if not __debug__ or Path(os.environ["PYTHONPATH"]) != Path.cwd() / "src": sys.exit(12)
"""
    monkeypatch.setattr(
        gate, "commands", lambda fast: [[sys.executable, "-c", check, str(sentinel)]]
    )
    assert gate.main(["--json", str(tmp_path / "index.json")]) == 0
    assert sentinel.read_text(encoding="utf-8") == "synthetic old report"
