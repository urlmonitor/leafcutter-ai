"""
MODULE: kernel.standalone_agent.effective_rights
GOAL: Compute what one role may do in one invocation: the strict intersection of its template
    grants, the caller's grant, the invocation scope, the repository policy and the provider.
BUSINESS CONTEXT: DK-700a-5-vii. A rule may require a right and never creates one. There is
    no per-role permission table and no free text is read as authority: the template side
    comes only from the installed catalog's ``tools`` declaration.
ARCHITECTURE: compute_effective_rights() is pure. role_rights() gathers the five sources for
    a standalone proposal run; kernel.standalone_agent.runner calls it at admission and again
    before the provider call and before publication. The repository policy and the provider
    capabilities are role-independent.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kernel.standalone_agent.errors import fail_admission

#: What each template tool lets a role do. A tool not named here grants nothing.
_TOOL_RIGHTS = {
    "Read": "read", "Grep": "read", "Glob": "read", "Write": "write", "Edit": "write",
    "Bash": "shell", "Agent": "dispatch", "Skill": "skill",
    "WebFetch": "network", "WebSearch": "network",
}
#: A standalone run reads supplied sources and writes proposals; nothing else is ever allowed.
REPOSITORY_POLICY = frozenset({"read", "write"})
#: Both runnable backends are tool-free: they see supplied evidence and return a proposal.
#: A provider not listed here has no rights. 'codex' is listed so that its missing adapter is
#: reported as an unavailable provider by the dispatcher, which starts nothing for it.
_PROVIDER_RIGHTS = {
    "scripted": frozenset({"read", "write"}),
    "claude": frozenset({"read", "write"}),
    "codex": frozenset({"read", "write"}),
}
#: The operations every standalone proposal run performs.
REQUIRED = frozenset({"read", "write"})


def compute_effective_rights(
    *, template: frozenset[str], caller: frozenset[str], scope: frozenset[str],
    policy: frozenset[str], provider: frozenset[str], required: frozenset[str] = frozenset(),
) -> frozenset[str]:
    """Intersect the five sources and check that every required right survived.

    Args:
        template: What the role's canonical template grants.
        caller: What the verified caller grants.
        scope: What this invocation is about.
        policy: What the repository allows.
        provider: What the selected provider can do.
        required: Preconditions of this run; they never add a right.

    Returns:
        frozenset[str]: The effective rights.

    Raises:
        AdmissionError: If a required right is not effective, naming it.
    """
    effective = template & caller & scope & policy & provider
    missing = sorted(required - effective)
    if missing:
        fail_admission(
            f"Missing required right(s): {', '.join(missing)}. No provider started."
        )
    return effective


def _tool_names(tools: object) -> list[str]:
    """The declared tool names; only a string or a list of strings declares any."""
    if isinstance(tools, str):
        return [name.strip() for name in tools.split(",")]
    if isinstance(tools, list) and all(isinstance(name, str) for name in tools):
        return [name.strip() for name in tools]
    return []


def _names_a_surface(mutates: object) -> bool:
    """True when at least one ``mutates`` entry names a surface other than 'none'."""
    if not isinstance(mutates, list):
        return False
    surfaces = (entry.get("surface") for entry in mutates if isinstance(entry, dict))
    return any(isinstance(surface, str) and surface.strip().lower() not in ("", "none")
               for surface in surfaces)


def template_rights(entry: Mapping[str, Any]) -> frozenset[str]:
    """Return the rights a catalog entry's declarations grant.

    ``tools`` grants; a role whose ``mutates`` names no surface may not write whatever its
    tools say.
    """
    names = _tool_names(entry.get("tools"))
    rights = {_TOOL_RIGHTS[name] for name in names if name in _TOOL_RIGHTS}
    if not _names_a_surface(entry.get("mutates")):
        rights.discard("write")
    return frozenset(rights)


def role_rights(
    entry: Mapping[str, Any], role_policy: Mapping[str, Any], provider: str,
    required: frozenset[str] = REQUIRED,
) -> frozenset[str]:
    """Compute one proposal run's effective rights and require those the run needs.

    Args:
        entry: The role's installed catalog entry.
        role_policy: The caller's validated ``role_policy``.
        provider: The selected backend; an unknown name has no rights.
        required: What the role's profile needs: read and proposal write, or read alone
            for a role that only returns a decision.

    Returns:
        frozenset[str]: The effective rights.

    Raises:
        AdmissionError: If a required right is not effective.
    """
    caller = set()
    if role_policy.get("read_roots"):
        caller.add("read")
    if role_policy.get("write_mode") == "proposal-only":
        caller.add("write")
    return compute_effective_rights(
        template=template_rights(entry), caller=frozenset(caller), scope=required,
        policy=REPOSITORY_POLICY, provider=_PROVIDER_RIGHTS.get(provider, frozenset()),
        required=required,
    )


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 12:04 [python-coder]: New module. Rights are derived from the catalog's template
#   declarations and intersected with caller, scope, policy and provider. (#DK-700a-5-vii)
# - 2026-12-24 18:00 [python-coder]: Only a string or list of strings declares tools; no
#   ``mutates`` means no write; an unknown provider has no rights. (#DK-700a-5-vii)
# - 2026-12-24 21:00 [python-coder]: The required rights come from the role profile; a surface
#   named 'none' is no surface. (#DK-700a-5-x)
# - 2026-12-24 21:00 [python-coder]: A ``mutates`` entry counts only when it names a
#   surface. (#DK-700a-5-vii)
# ====================================================================
