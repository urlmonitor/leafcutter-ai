"""
MODULE: kernel.standalone_agent.families.admitted
GOAL: The records shared by the runner and its role families: what admission resolved and the
    provider's private candidate.
BUSINESS CONTEXT: DK-700a-5-xi. Every role passes the same stages; only the family detail
    differs.
ARCHITECTURE: Data only. kernel.standalone_agent.runner builds an AdmittedRun from a family's
    detail (kernel.standalone_agent.families.ba_family / build_family).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple, TypedDict, cast

from kernel.contracts.capability import CapabilityResult
from kernel.contracts.work import CapabilityInvocation
from kernel.standalone_agent.ba.claude import LiveContext
from kernel.standalone_agent.flow_resolution import FlowContext
from kernel.standalone_agent.invocation import BaInput
from kernel.standalone_agent.parent_lookup import ParentMeta, RequestDetail
from kernel.standalone_agent.families.profiles import RoleProfile


class Policy(TypedDict):
    """The caller's read area and write mode."""

    read_roots: list[str]
    write_mode: str


class Limits(TypedDict):
    """The caller's budgets for one run."""

    reads: int
    tokens: int
    seconds: int


class Assignment(TypedDict):
    """Fields every installed assignment schema guarantees."""

    goal: str
    role: str
    role_policy: Policy
    limits: Limits


@dataclass(frozen=True)
class BaDetail:
    """What only the business-analyst family resolves."""

    ba_input: BaInput
    flow_ctx: FlowContext | RequestDetail
    """The resolved flow, or for an assignment without one what its request is answered from."""
    parent_meta: ParentMeta


@dataclass(frozen=True)
class AdmittedRun:
    """Everything admission resolved, held until the run is validated and published."""

    request: Assignment
    profile: RoleProfile
    entry: dict[str, Any]
    """The role's installed catalog entry (the template side of its rights)."""
    invocation: CapabilityInvocation
    detail: Any
    live_context: LiveContext
    output_target: Path
    workspace: Path
    install_root: Path
    schemas: dict[str, dict[str, Any]]
    started: float

    @property
    def ba_input(self) -> BaInput:
        """The business-analyst family's validated input."""
        return cast(BaDetail, self.detail).ba_input

    @property
    def flow_ctx(self) -> FlowContext | RequestDetail:
        """The business-analyst family's resolved flow."""
        return cast(BaDetail, self.detail).flow_ctx

    @property
    def parent_meta(self) -> ParentMeta:
        """The business-analyst family's parent criterion."""
        return cast(BaDetail, self.detail).parent_meta


class Candidate(NamedTuple):
    """The provider's private result: not validated and not externally visible yet."""

    result: CapabilityResult
    proposals: list[Any]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 12:04 [python-coder]: Moved AdmittedRun and Candidate out of the runner so several
#   role families can share them. (#DK-700a-5-xi)
# ====================================================================
