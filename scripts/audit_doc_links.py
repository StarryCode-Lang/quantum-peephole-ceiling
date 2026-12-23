"""Check relative Markdown links for dangling targets.

External URLs (http/https/mailto), pure anchors (#...), and explicit archive
pointers (``archive:pre-cleanup-...`` or ``git show <tag>:<path>`` examples inside
code spans/fences) are intentionally not filesystem links.

Usage:
    python scripts/audit_doc_links.py            # exit 1 if broken links exist
    python scripts/audit_doc_links.py --json     # machine-readable report
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
SKIP_PARTS = {".git", ".venv", ".workbuddy", "build", "dist", "node_modules", ".pytest_cache"}
LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(([^)]+)\)|!\[[^\]]*\]\(([^)]+)\)")


def _strip_fences(text: str) -> str:
    out: list[str] = []
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if not fenced:
            out.append(line)
    return "\n".join(out)


def find_broken_links(root: Path = ROOT) -> list[dict[str, str]]:
    root = Path(root).resolve()
    broken: list[dict[str, str]] = []
    md_files = [p for p in sorted(root.rglob("*.md")) if not (set(p.relative_to(root).parts) & SKIP_PARTS)]
    for md in md_files:
        text = _strip_fences(md.read_text(encoding="utf-8", errors="ignore"))
        for match in LINK_RE.finditer(text):
            raw = next(g for g in match.groups() if g).strip()
            # Drop optional title: [x](path "title")
            if raw.startswith("<") and ">" in raw:
                raw = raw[1 : raw.index(">")]
            elif " " in raw:
                raw = raw.split()[0]
            target = unquote(raw.split("#", 1)[0]).strip()
            if not target or target.startswith(("http://", "https://", "mailto:", "archive:", "git+")):
                continue
            candidate = root / target.lstrip("/") if target.startswith("/") else (md.parent / target)
            ok = candidate.exists() or (root / target.lstrip("/")).exists()
            if not ok:
                broken.append(
                    {
                        "file": md.relative_to(root).as_posix(),
                        "link": raw,
                    }
                )
    return broken


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    broken = find_broken_links(args.root)
    if args.json:
        print(json.dumps({"ok": not broken, "count": len(broken), "broken": broken}, indent=2))
    else:
        print(f"checked Markdown links under {args.root}: broken={len(broken)}")
        for item in broken[:50]:
            print(f"  {item['file']} -> {item['link']}")
    return 0 if not broken else 1


if __name__ == "__main__":
    raise SystemExit(main())
