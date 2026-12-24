"""
MODULE: kernel.standalone_agent.families.build_case
GOAL: The admitted material of one build assignment, as the authors and the checks see it.
BUSINESS CONTEXT: DK-700a-5-xi. A build specialist works from supplied sources only.
ARCHITECTURE: Data and one pure helper; shared by build_family and build_authors.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BuildCase:
    """One admitted build assignment's sources."""

    ac: str
    criteria: str
    design: list[dict[str, Any]]
    """The record's test_spec entries (empty for a role that needs none)."""
    targets: dict[str, str]
    """Target path to current text ('' when the file does not exist yet)."""
    supplied_tests: dict[str, str]
    source_hash: str
    """Hash of the record, target and supplied-test texts this run was given."""


@dataclass(frozen=True)
class ProposedFile:
    """One proposed file: its workspace-relative path and full text."""

    filename: str
    data: str


def designed_folders(design: list[dict[str, Any]]) -> tuple[str, ...]:
    """Return the test design's target folders, each ending in '/'."""
    folders = (str(item.get("target_dir") or "").strip("/") for item in design)
    return tuple(sorted({f"{folder}/" for folder in folders if folder}))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 12:04 [python-coder]: New module. (#DK-700a-5-xi)
# ====================================================================
