"""
MODULE: kernel.standalone_agent.families.sources
GOAL: Read consumer files for an admitted run, inside the caller's read area and charged
    against its read budget.
BUSINESS CONTEXT: DK-700a-5-xi / DK-700a-5-x. Every family reads its sources through this one
    reader, so the containment and budget rules cannot drift between them.
ARCHITECTURE: Used by build_family and the planning family at admission only. Which paths a
    caller may name at all is the family's own decision (build_paths).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from kernel.standalone_agent.errors import fail_admission
from kernel.standalone_agent.paths import ensure_within_read_roots, resolve_in_workspace
from kernel.standalone_agent.read_budget import ReadLedger


class Sources:
    """Reads consumer files inside the granted read area, charging the read budget."""

    def __init__(self, workspace: Path, read_roots: list[str], ledger: ReadLedger) -> None:
        """Hold the resolved workspace, the granted read roots and the read budget."""
        self.workspace, self.read_roots, self.ledger = workspace, read_roots, ledger
        #: SHA-256 of every file read, by the path asked for.
        self.seen: dict[str, str] = {}

    def read(self, relative: str, label: str) -> str:
        """Return one permitted file's text with its line endings, or refuse admission."""
        path = resolve_in_workspace(self.workspace, relative, label=label)
        ensure_within_read_roots(self.workspace, path, self.read_roots, label=label)
        if not path.is_file():
            fail_admission(f"Missing {label} '{relative}'. No provider started.")
        self.ledger.charge(relative)
        try:
            with path.open(encoding="utf-8", newline="") as handle:
                text = handle.read()
        except (OSError, UnicodeError) as exc:
            fail_admission(f"Cannot read {label} '{relative}': {exc}")
        # The first digest stays: a later read must not adopt an edit made during the run.
        self.seen.setdefault(relative, hashlib.sha256(text.encode("utf-8")).hexdigest())
        return text


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 21:00 [python-coder]: Moved from build_family unchanged so the planning family reads
#   through the same reader. (#DK-700a-5-x)
# - 2026-12-24 23:00 [python-coder]: Remembers what it read, so a run can refuse sources that
#   changed before it publishes. (#DK-700a-5-x)
# - 2026-12-24 23:45 [python-coder]: A file read again keeps its first digest, so an edit
#   made during the provider call is still seen. (#DK-700a-5-x)
# ====================================================================
