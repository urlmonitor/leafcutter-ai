"""
MODULE: kernel.standalone_agent.families.planning.case
GOAL: The admitted material of one planning assignment, as the author and the checks see it.
BUSINESS CONTEXT: DK-700a-5-x. A planning specialist works from supplied sources only.
ARCHITECTURE: Data only. ``evidence`` goes to the provider; ``facts`` are what the checks
    hold the answer against and are never sent.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PlanningCase:
    """One admitted planning assignment's sources."""

    evidence: dict[str, Any]
    facts: dict[str, Any] = field(default_factory=dict)
    source_hash: str = ""
    shrink: Callable[[PlanningCase], PlanningCase | None] | None = None
    """For a prompt over its allowance: answers a case that names what it no longer sends, or
    None when nothing more may be left out."""


@dataclass(frozen=True)
class Gathering:
    """What a role's gather function is handed: the role, its inputs and the source reader."""

    role: str
    inputs: dict[str, Any]
    sources: Any
    install_root: Any
    handoff_from: str = ""


@dataclass(frozen=True)
class FieldsForm:
    """How a role answers that returns the contents of its fields instead of file texts."""

    shape: Callable[[dict[str, Any]], dict[str, Any]]
    """Takes the admitted schemas by name; answers the shape of the whole reply."""
    frame: str
    """The live protocol frame, in place of the one for file texts."""
    files: Callable[[PlanningCase, Any, dict[str, Any]], dict[str, str]]
    """Takes the case, the reply and its shape; answers the proposed files or refuses."""


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 21:00 [python-coder]: New module. (#DK-700a-5-x)
# - 2026-12-25 [python-coder]: A role may say how its oversized case is made smaller.
#   (#DK-900b-2)
# - 2026-12-30 [python-coder]: FieldsForm, an answer of field contents. (#DK-900d-2-v)
# ====================================================================
