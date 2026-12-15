"""The v3 plan and its evidence index must distinguish models and source data."""

import re
from pathlib import Path

import pytest

DOCS = Path(__file__).resolve().parents[2] / "docs"
ROW = re.compile(r"^\|\s*(V\d{2}|SRC-\d+)\s*\|\s*([^|]+?)\s*\|", re.M)
TARGETS = {
    "V06": "两个现有模型的沿轨求值与原有 ModelService 对照",
    "V07": "伪第三模型及不可用模型",
    "SRC-01": "真实源端到端核验",
}


def rows(text):
    result = {}
    for key, name in ROW.findall(text):
        if key in result:
            raise ValueError(f"duplicate orbit acceptance ID {key}")
        result[key] = name
    return result


def test_v3_targets_and_evidence_index():
    plan = rows((DOCS / "DEVELOPMENT_PLAN/V3.md").read_text(encoding="utf-8"))
    assert set(plan) >= {f"V{i:02}" for i in range(1, 15)}
    assert plan["V07"] == TARGETS["V07"]
    assert plan["V06"] == TARGETS["V06"]
    assert "SRC-01" not in plan
    evidence = rows((DOCS / "ORBIT_VALIDATION.md").read_text(encoding="utf-8"))
    for key, target in TARGETS.items():
        assert evidence[key] == target


def check_usage(text):
    # Historical wording belongs in the build log. Current references must be unambiguous.
    for line_num, line in enumerate(text.splitlines(), 1):
        if re.search(r"V06\s*[/、]\s*V07|(?:真实源|原生)\s*V07|V07\s*[:：]?\s*真实源", line):
            raise ValueError(f"ambiguous V07 at line {line_num}: {line}")


@pytest.mark.parametrize("doc", ["ACCEPTANCE.md", "ORBIT_VALIDATION.md", "OPEN_ISSUES.md"])
def test_current_references(doc):
    check_usage((DOCS / doc).read_text(encoding="utf-8"))


def test_rejects_duplicate_identifiers_and_ambiguous_references():
    for key in TARGETS:
        with pytest.raises(ValueError, match=f"duplicate.*{key}"):
            rows(f"| {key} | A | test |\n|{key}| B | test |")
    for bad in ("原生 V06/V07", "真实源 V07", "V07：真实源"):
        with pytest.raises(ValueError, match="ambiguous V07"):
            check_usage(bad)
