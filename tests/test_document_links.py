"""Lightweight documentation link hygiene (replaces hardcoded prose-string tests)."""

from __future__ import annotations

from pathlib import Path

from scripts.audit_doc_links import find_broken_links

ROOT = Path(__file__).resolve().parents[1]


def test_repository_markdown_links_have_no_broken_targets() -> None:
    broken = find_broken_links(ROOT)
    assert broken == [], f"broken Markdown links found: {broken[:20]}"


def test_link_checker_flags_missing_and_allows_archive_pointers(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "exists.md").write_text("# ok\n", encoding="utf-8")
    (tmp_path / "sub" / "doc.md").write_text(
        "[ok](../exists.md)\n"
        "[url](https://example.org/missing)\n"
        "[arch](archive:pre-cleanup-2026-12-23/old/file.py)\n"
        "[bad](../does_not_exist.md)\n"
        "```\n[inside_code](../also_ignored.md)\n```\n",
        encoding="utf-8",
    )
    broken = find_broken_links(tmp_path)
    assert broken == [{"file": "sub/doc.md", "link": "../does_not_exist.md"}]
