"""
MODULE: test_km_300b_1_doc_index_stable_order
GOAL: Tests for KM-300b-1 -- "Entries in the documentation map appear in the
    same order on every operating system".
BUG: scripts/generate_doc_index.py sorts host Path objects. Windows path objects
    compare case-insensitively, so a map generated on Windows is re-ordered
    compared with the Linux-generated committed docs/INDEX.md.
RULE: case-sensitive code-point order over the forward-slash repo-relative path,
    compared segment by segment (PurePosixPath ordering).
ARCHITECTURE: temp docs trees; direct import of the generator, plus one
    subprocess run of its CLI. The case-order assertions are red only on a
    case-insensitive host (Windows); the docstring assertion is red on every
    host until the rule is documented.

# covers: KM-300b-1
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO_ROOT / "scripts" / "generate_doc_index.py"
sys.path.insert(0, str(_REPO_ROOT / "scripts"))
import generate_doc_index as gdi  # noqa: E402

_RETRO = "docs/retrospectives"
# Code-point order. Zeta/alpha is the discriminating pair: the four names from
# the AC alone sort the same with and without case folding.
_RETRO_ORDERED = [
    f"{_RETRO}/2026-05-22-epic-antigravity-support.md",
    f"{_RETRO}/EPIC-ACDrivenDevelopment.md",
    f"{_RETRO}/EPIC-AcPatternEnforcementIsMechanically.md",
    f"{_RETRO}/Zeta-retro.md",
    f"{_RETRO}/alpha-retro.md",
    f"{_RETRO}/epic-lowercase-example.md",
]
_CREATION_ORDER = [5, 2, 3, 0, 4, 1]
_MTIME_RANKS = [3, 0, 5, 2, 1, 4]


def _write_page(root: Path, rel: str) -> Path:
    """Write a minimal documentation page at ``rel`` below ``root``.

    Args:
        root: Temp repository root.
        rel: Forward-slash repo-relative path of the page.

    Returns:
        The path of the written page.
    """
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("---\ndescription: A page.\n---\n\n# Page\n", encoding="utf-8")
    return path


def _make_shuffled_retrospectives(root: Path) -> None:
    """Create the retrospectives with creation order and mtimes unlike name order.

    Args:
        root: Temp repository root.
    """
    for index in _CREATION_ORDER:
        path = _write_page(root, _RETRO_ORDERED[index])
        stamp = 1_700_000_000 + _MTIME_RANKS[index] * 3600
        os.utime(path, (stamp, stamp))


def _section_paths(content: str, heading: str) -> list[str]:
    """Return the link texts listed under one section, in map order.

    Args:
        content: Generated map text.
        heading: Section heading without the ``## `` prefix.

    Returns:
        Repo-relative paths in the order the section lists them.
    """
    body = content.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]
    return re.findall(r"\[([^\]]+)\]\([^)]+\)", body)


class TestDocIndexStableOrder(unittest.TestCase):
    """KM-300b-1: one fixed, host-independent ordering rule."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_retrospectives_order_is_code_point_by_posix_path(self):
        # covers: KM-300b-1
        # angle: criterion
        """Retrospectives rows follow case-sensitive code-point order."""
        _make_shuffled_retrospectives(self.root)

        listed = _section_paths(gdi.generate_index(self.root), "Retrospectives")

        self.assertEqual(listed, _RETRO_ORDERED)

    def test_recursive_section_order_is_segment_wise(self):
        # covers: KM-300b-1
        # angle: boundary
        """a/... sorts before a-b/..., which a whole-string sort would reverse."""
        expected = [
            "docs/reference/a/x.md",
            "docs/reference/a/z.md",
            "docs/reference/a-b/x.md",
        ]
        for rel in reversed(expected):
            _write_page(self.root, rel)

        listed = _section_paths(gdi.generate_index(self.root), "Reference")

        self.assertEqual(listed, expected)

    def test_section_order_follows_declared_list(self):
        # covers: KM-300b-1
        # angle: criterion
        """Headings follow the declared list, not the folder creation order."""
        for _heading, rel, recursive in reversed(gdi._CATEGORIES):
            _write_page(self.root, rel if recursive is None else f"{rel}/page.md")

        content = gdi.generate_index(self.root)

        self.assertEqual(
            re.findall(r"^## (.+)$", content, flags=re.MULTILINE),
            [
                "Components",
                "Architecture Diagrams",
                "Architecture Decision Records (ADRs)",
                "How-To Guides",
                "Reference",
                "Explanation",
                "Conventions",
                "Retrospectives",
                "Glossary",
            ],
        )

    def test_generator_docstring_states_ordering_rule(self):
        # covers: KM-300b-1
        # angle: criterion
        """The module docstring states the fixed comparison rule."""
        doc = " ".join((gdi.__doc__ or "").split()).lower()

        self.assertRegex(doc, r"case[- ]sensitive")
        self.assertRegex(doc, r"code[- ]point")
        self.assertRegex(doc, r"forward[- ]slash")

    def test_cli_written_map_orders_every_section_by_code_point(self):
        # covers: KM-300b-1
        # angle: reachability
        """The CLI writes a map ordered by the rule, in a non-recursive section too."""
        _make_shuffled_retrospectives(self.root)
        adrs = [
            "docs/architecture/adrs/ADR-002-Zeta.md",
            "docs/architecture/adrs/ADR-002-alpha.md",
        ]
        for rel in reversed(adrs):
            _write_page(self.root, rel)

        result = subprocess.run(
            [sys.executable, str(_SCRIPT), "--repo-root", str(self.root)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        content = (self.root / "docs" / "INDEX.md").read_text(encoding="utf-8")

        self.assertEqual(_section_paths(content, "Retrospectives"), _RETRO_ORDERED)
        self.assertEqual(
            _section_paths(content, "Architecture Decision Records (ADRs)"), adrs
        )


if __name__ == "__main__":
    unittest.main()
