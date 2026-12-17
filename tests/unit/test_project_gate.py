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
    assert any("--cov-branch" in cmd and "--cov=src/thermodensity" in cmd for cmd in full)
    expected = {path.name for path in (ROOT / "tests/js").glob("*.cjs")} - {"view-fixtures.cjs"}
    assert {Path(cmd[1]).name for cmd in full if cmd[0] == "node"} == expected
    assert any(
        "scripts/acceptance/verify_web_console.py" in cmd and "--clean" in cmd for cmd in full
    )
    assert all("--data-root" not in cmd for cmd in full)


@pytest.mark.parametrize("failure", [0, 7, 127])
def test_offline_gate_writes_evidence_and_blocks_failure(gate, tmp_path, monkeypatch, failure):
    report = tmp_path / "report.json"
    passed = coverage_probe(
        coverage_fixture(gate, tmp_path, monkeypatch), "import os; assert 'SKIP' not in os.environ"
    )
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
    probe = coverage_probe(coverage_fixture(gate, tmp_path, monkeypatch), check)
    probe.insert(3, str(sentinel))
    monkeypatch.setattr(gate, "commands", lambda fast: [probe])
    assert gate.main(["--json", str(tmp_path / "index.json")]) == 0
    assert sentinel.read_text(encoding="utf-8") == "synthetic old report"


def coverage_fixture(gate, tmp_path, monkeypatch):
    root = tmp_path / "package"
    for scope in ("compute", "core", "orbit", "models", "data", "web"):
        folder = root / scope
        folder.mkdir(parents=True)
        (folder / "module.py").touch()
    monkeypatch.setattr(gate, "SOURCE", root)
    return {
        "meta": {"branch_coverage": True},
        "files": {
            str(path): {
                "summary": {
                    "covered_lines": 100,
                    "num_statements": 100,
                    "covered_branches": 100,
                    "num_branches": 100,
                }
            }
            for path in root.rglob("*.py")
        },
    }


def coverage_probe(data, script=""):
    write = """
import sys
from pathlib import Path
path = sys.argv[-1].split('json:',1)[1]
Path(path).write_text(DATA, encoding='utf-8')
""".replace("DATA", repr(json.dumps(data)))
    return [sys.executable, "-c", script + "\n" + write, "--cov=src/thermodensity"]


def test_gate_requires_branch_statistics_and_all_sources(gate, tmp_path, monkeypatch):
    data = coverage_fixture(gate, tmp_path, monkeypatch)
    assert gate.coverage_summary(data)["passed"]
    extra = str(tmp_path / "external" / "synthetic.py")
    data["files"][extra] = next(iter(data["files"].values()))
    with pytest.raises(ValueError, match="source"):
        gate.coverage_summary(data)
    del data["files"][extra]
    data["meta"]["branch_coverage"] = False
    with pytest.raises(ValueError, match="branch"):
        gate.coverage_summary(data)
    data["meta"]["branch_coverage"] = True
    row = next(iter(data["files"].values()))["summary"]
    row["covered_branches"] = 101
    with pytest.raises(ValueError, match="count"):
        gate.coverage_summary(data)
    data["files"].pop(next(iter(data["files"])))
    with pytest.raises(ValueError, match="source"):
        gate.coverage_summary(data)


@pytest.mark.parametrize("metric,minimum", [("statements", 97), ("branches", 90)])
def test_gate_compares_exact_counts_before_rounding(gate, metric, minimum):
    assert (
        dict(zip(("statements", "branches"), gate.COVERAGE_FLOORS["total"], strict=True))[metric]
        == minimum
    )
    at_limit = gate.coverage_metric(minimum * 1000, 100000, minimum)
    assert at_limit["passed"]
    below = gate.coverage_metric(minimum * 1000 - 1, 100000, minimum)
    assert not below["passed"]
    assert below["percent"] == at_limit["percent"]
    with pytest.raises(ValueError):
        gate.coverage_metric(0, 0, minimum)


@pytest.mark.parametrize(
    "scope,metric,count",
    [
        ("orbit", "covered_lines", 97),
        ("compute", "covered_lines", 98),
        ("models", "covered_branches", 89),
        ("web", "covered_lines", 81),
        ("web", "covered_branches", 39),
    ],
)
def test_full_gate_blocks_regressions_and_preserves_counts(
    gate, tmp_path, monkeypatch, scope, metric, count
):
    data = coverage_fixture(gate, tmp_path, monkeypatch)
    data["files"][str(gate.SOURCE / scope / "module.py")]["summary"][metric] = count
    monkeypatch.setattr(gate, "commands", lambda fast: [coverage_probe(data)])
    path = tmp_path / "failure.json"
    assert gate.main(["--json", str(path)]) == 1
    report = json.loads(path.read_text())
    assert report["status"] == "failed"
    coverage = report["coverage"]
    key = "statements" if metric == "covered_lines" else "branches"
    assert coverage["total"][key]["covered"] == 500 + count
    assert not coverage["passed"]
    target = "total" if scope == "web" else scope
    assert not coverage[target][key]["passed"]


@pytest.mark.parametrize("argument", ["--cov=src/thermodensity", "--no-cov"])
def test_no_coverage_evidence_blocks_full_gate(gate, tmp_path, monkeypatch, argument):
    monkeypatch.setattr(gate, "commands", lambda fast: [[sys.executable, "-c", "pass", argument]])
    path = tmp_path / "failure.json"
    assert gate.main(["--json", str(path)]) == 1
    assert json.loads(path.read_text())["status"] == "failed"


def test_combined_minimum_is_weighted_by_opportunities(gate, tmp_path, monkeypatch):
    data = coverage_fixture(gate, tmp_path, monkeypatch)
    row = data["files"][str(gate.SOURCE / "web/module.py")]["summary"]
    row.update(covered_branches=450, num_branches=500)
    summary = gate.coverage_summary(data)
    total = summary["total"]
    assert total["statements"]["passed"] and total["branches"]["passed"]
    assert total["combined"]["covered"] == 1550 and total["combined"]["total"] == 1600
    assert not total["combined"]["passed"] and not summary["passed"]
    row["covered_branches"] = 452
    assert gate.coverage_summary(data)["passed"]


@pytest.mark.parametrize("payload", ["{", "{}", '{"files": [], "meta":{"branch_coverage":true}}'])
def test_malformed_coverage_json_fails_with_evidence(gate, tmp_path, monkeypatch, payload):
    command = [
        sys.executable,
        "-c",
        "import sys; from pathlib import Path; "
        f"Path(sys.argv[-1].split('json:',1)[1]).write_text({payload!r})",
        "--cov=src/thermodensity",
    ]
    monkeypatch.setattr(gate, "commands", lambda fast: [command])
    path = tmp_path / "malformed.json"
    assert gate.main(["--json", str(path)]) == 1
    report = json.loads(path.read_text())
    assert report["status"] == "failed" and report["error"]
