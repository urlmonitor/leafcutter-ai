"""
MODULE: kernel.standalone_agent.families.build_case
GOAL: The admitted material of one build assignment, as the authors and the checks see it.
BUSINESS CONTEXT: DK-700a-5-xi. A build specialist works from supplied sources only.
ARCHITECTURE: Data and pure helpers; shared by build_family and build_authors. The planning
    authors use ProposedFile and answer_shape too.
"""

from __future__ import annotations

from dataclasses import dataclass, field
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
    producer: str
    """The id in profiles.PRODUCERS; it rules the proposal and is not part of the evidence."""
    linked_files: dict[str, str] = field(default_factory=dict)
    """Page authors only: path to text of the files the record's doc_links name, to read only."""
    left_out_files: dict[str, str] = field(default_factory=dict)
    """Page authors only: path to the reason a linked file is not sent."""
    page_facts: dict[str, Any] = field(default_factory=dict)
    """Page authors only: the day and the project's component ids, for the frontmatter."""


@dataclass(frozen=True)
class ProposedFile:
    """One proposed file: its workspace-relative path and full text."""

    filename: str
    data: str


def designed_folders(design: list[dict[str, Any]]) -> tuple[str, ...]:
    """Return the test design's target folders, each ending in '/'."""
    folders = (str(item.get("target_dir") or "").strip("/") for item in design)
    return tuple(sorted({f"{folder}/" for folder in folders if folder}))


def answer_shape(output_schema: dict[str, Any]) -> dict[str, Any]:
    """Return the shape of a live answer: the role's output and the text of each file.

    Args:
        output_schema: The role's installed output schema.

    Returns:
        dict: Plain JSON Schema that names no provider and declares no draft.
    """
    return {
        "type": "object", "additionalProperties": False, "required": ["output", "contents"],
        "properties": {
            "output": {key: value for key, value in output_schema.items() if key != "$schema"},
            "contents": {"type": "object", "additionalProperties": {"type": "string"}},
        },
    }


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: answer_shape(), the one shape of a live answer. (#DK-900b-2-vi)
# - 2026-12-29 [python-coder]: BuildCase carries its producer. (#BO-3500e-1)
# - 2026-12-30 [python-coder]: The files a page author reads. (#BO-3500e-3)
# - 2026-12-24 12:04 [python-coder]: New module. (#DK-700a-5-xi)
# ====================================================================
