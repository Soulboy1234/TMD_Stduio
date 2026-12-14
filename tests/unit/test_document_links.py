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


def test_project_document_links():
    missing = []
    headings = {}
    docs = list(ROOT.glob("*.md"))
    for directory in (".github", "docs", "src", "tests"):
        docs.extend((ROOT / directory).rglob("*.md"))
    for doc in docs:
        for link in re.findall(r"\]\(([^\s)]+)\)", doc.read_text(encoding="utf-8")):
            url = urlsplit(link)
            if url.scheme or url.netloc:
                continue
            target = (doc.parent / unquote(url.path)).resolve() if url.path else doc
            if not target.exists():
                missing.append((doc.relative_to(ROOT), link))
            elif url.fragment and target.suffix == ".md":
                if target not in headings:
                    headings[target] = heading_ids(target)
                if unquote(url.fragment) not in headings[target]:
                    missing.append((doc.relative_to(ROOT), link))
    assert not missing, missing
