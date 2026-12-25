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


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 21:00 [python-coder]: New module. (#DK-700a-5-x)
# - 2026-12-25 [python-coder]: A role may say how its oversized case is made smaller.
#   (#DK-900b-2)
# ====================================================================
