"""Offline checks for relative links and heading references in project documentation."""

import re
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
