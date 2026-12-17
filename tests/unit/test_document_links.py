"""Offline checks for relative links and heading references in project documentation."""

import re
from hashlib import sha256
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]


def heading_ids(doc: Path) -> set[str]:
    ids = set()
    for title in re.findall(r"^#{1,6}\s+(.+)$", doc.read_text(encoding="utf-8"), re.MULTILINE):
        label = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", title)
        slug = re.sub(r"[^\w -]", "", label.strip().lower()).replace(" ", "-")
        candidate = slug
        number = 0
        while candidate in ids:
            number += 1
            candidate = f"{slug}-{number}"
        ids.add(candidate)
    return ids


def broken_links(root: Path) -> list[tuple[Path, str]]:
    missing = []
    headings = {}
    docs = list(root.glob("*.md"))
    for directory in (".github", "docs", "src", "tests"):
        docs.extend((root / directory).rglob("*.md"))
    for doc in docs:
        for link in re.findall(r"\]\(([^\s)]+)\)", doc.read_text(encoding="utf-8")):
            url = urlsplit(link)
            if url.scheme or url.netloc:
                continue
            target = (doc.parent / unquote(url.path)).resolve() if url.path else doc
            if not target.exists():
                missing.append((doc.relative_to(root), link))
            elif url.fragment and target.suffix == ".md":
                if target not in headings:
                    headings[target] = heading_ids(target)
                if unquote(url.fragment) not in headings[target]:
                    missing.append((doc.relative_to(root), link))
    return missing


def test_project_document_links():
    assert not (missing := broken_links(ROOT)), missing


def test_missing_heading_blocks_document_check(tmp_path):
    (tmp_path / "README.md").write_text(
        "[ok](guide.md#已存在) [broken](guide.md#缺失)", encoding="utf-8"
    )
    (tmp_path / "guide.md").write_text("# 已存在", encoding="utf-8")
    assert broken_links(tmp_path) == [(Path("README.md"), "guide.md#缺失")]


def test_storyboard_pair_matches_audited_files():
    """CO-07. Check both restored paths and bytes without requiring local Git history."""
    manifest = ROOT / "docs/promo/storyboard.sha256"
    entries = [line.split("  ") for line in manifest.read_text(encoding="ascii").splitlines()]
    assert sorted(path for _, path in entries) == [
        "docs/PROMO_STORYBOARD.md",
        "docs/promo/keyframes.jpg",
    ]
    for digest, path in entries:
        original = ROOT / path
        assert original.is_file() and not original.is_symlink(), path
        assert sha256(original.read_bytes()).hexdigest() == digest, path


def test_storyboard_history_keeps_issue_and_original_references():
    # A deleted link or a link to another existing file passes broken_links().
    docs = ROOT / "docs"
    audit = (docs / "AUDIT_5_1_2.md").read_text(encoding="utf-8")
    issues = re.findall(r"^\|\s*CO-07\s*\|([^|]+)", audit, re.M)
    assert len(issues) == 1 and "分镜" in issues[0] and "配图" in issues[0]
    for source, heading in (
        ("BUILD_LOG.md", "2026-12-15 《95 分钟后》宣传片讨论稿"),
        ("PROMO_STORM.md", "声画设计"),
    ):
        text = (docs / source).read_text(encoding="utf-8")
        section = text.partition(f"## {heading}\n")[2].partition("\n## ")[0]
        assert "](PROMO_STORYBOARD.md)" in section, source
    storyboard = (docs / "PROMO_STORYBOARD.md").read_text(encoding="utf-8")
    assert re.search(r"!\[[^\]]*\]\(promo/keyframes\.jpg\)", storyboard)
