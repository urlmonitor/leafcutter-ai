"""
MODULE: unit_tests/prompt_assembly/_bo_2000g_3_fixtures.py
COVERS: BO-2000g-3, BO-2000g-3-i, BO-2000g-3-ii, BO-2000g-4 -- builders for the temporary
    template trees the lint tests run over. Holds no tests.

GOAL: Build a ``<base>/templates`` tree shaped like the real one (``agents/``, ``skills/``,
    ``scripts/feedback/``) holding a synthetic signoff skill that defines the three read-only
    vocabularies in the shape ``_bo_2000g_3_support`` reads, and the REAL on-disk
    ``submit_failure_reasons.json`` copied verbatim. Real templates are never written.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from _bo_2000g_3_support import REASONS_REL, REPO_ROOT, SIGNOFF_REL

MARK = "<!-- heading-schema-illustration -->"
NOTE_LINE = "feedback-id: (not-a-signoff)"
PLACEHOLDERS = ("fb_<date>_<short-hash>", "<fb_id>", "fb_YYYY-MM-DD_XXXXXXXX")
REAL_ID = "fb_2026-05-08_aa112233"
HEADING = "### 2026-05-08 15:12 — python-coder (status: ok)"


def vocabulary_text(
    placeholders: tuple[str, ...] = PLACEHOLDERS, mark: str = MARK, *, drop: tuple[str, ...] = (),
    note_line: str = NOTE_LINE,
) -> str:
    """Markdown for the signoff skill's three definition sections; ``drop`` names sections to omit."""
    parts = ["# signoff (synthetic)\n"]
    if "placeholders" not in drop:
        bullets = "\n".join(f"- `{spelling}` -- listed spelling" for spelling in placeholders)
        parts.append(f"## Real-id placeholder spellings\n\n{bullets}\n")
    if "mark" not in drop:
        parts.append(f"## Heading-schema-illustration mark\n\nThe mark is `{mark}`; it exempts the one heading it annotates.\n")
    if "note" not in drop:
        parts.append(f"## The (not-a-signoff) value\n\nWrite `{note_line}` on a note; no submission is run.\n")
    return "\n".join(parts)


def example_block(heading: str, body: list[str], *, indent: str = "", fence: bool = True) -> str:
    """One example as a template carries it: optional fence, heading and body at ``indent``."""
    lines = [indent + heading, *(indent + line for line in body)]
    text = "\n".join(lines) + "\n"
    return f"{indent}```\n{text}{indent}```\n" if fence else text


def make_tree(
    base: Path, files: dict[str, str] | None = None, *, signoff_extra: str = "",
    vocabulary: str | None = None, reasons: str | None = None,
) -> Path:
    """Write ``<base>/templates`` and return it. ``files`` maps tree-relative paths to their text."""
    root = base / "templates"
    (root / "agents").mkdir(parents=True, exist_ok=True)
    signoff = root / SIGNOFF_REL
    signoff.parent.mkdir(parents=True, exist_ok=True)
    signoff.write_text((vocabulary if vocabulary is not None else vocabulary_text()) + "\n" + signoff_extra, encoding="utf-8")
    reasons_path = root / REASONS_REL
    reasons_path.parent.mkdir(parents=True, exist_ok=True)
    if reasons is None:
        shutil.copyfile(REPO_ROOT / "templates" / REASONS_REL, reasons_path)
    else:
        reasons_path.write_text(reasons, encoding="utf-8")
    for rel, text in (files or {}).items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return root


def line_of(text: str, needle: str) -> int:
    """1-based number of the first line of ``text`` that holds ``needle``."""
    for number, line in enumerate(text.splitlines(), start=1):
        if needle in line:
            return number
    message = f"{needle!r} not found in the text"
    raise AssertionError(message)


def failure_for(result: dict[str, Any], file: str, heading_line: int) -> dict[str, Any] | None:
    """The lint failure naming ``file`` at ``heading_line``, or None."""
    for failure in result["failures"]:
        if failure["file"] == file and failure["heading_line"] == heading_line:
            return dict(failure)
    return None
