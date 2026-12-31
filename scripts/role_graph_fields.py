"""
MODULE: role_graph_fields
GOAL: Compile a role template's graph frontmatter (ordered optional hook ids, declared
    prerequisites, bounded retry options) into the fields of its role-catalog entry, and refuse
    an unknown or ill-ordered hook id at build time instead of compiling it.
BUSINESS CONTEXT: DK-700f-4-v. The generic graph factory configures a role's graph from the
    installed role catalog with no per-role generated graph code; this module is the only place
    the build derives those fields, from the same frontmatter the build already parses. It also
    copies the template declarations the runtime rights are computed from (DK-700a-5-vii).
ARCHITECTURE: Pure functions over an already-parsed frontmatter dict, imported by
    build_phases_agents_skills._build_role_catalog. The known hook ids and their phases mirror
    the trusted registry the host supplies at run time; the run-time admission in
    kernel.standalone_agent.graph.hooks stays authoritative.
"""

from __future__ import annotations

from typing import Any

#: Known hook id prefix -> phase, in the order the phases must be declared.
HOOK_PHASES = {"prep": "preparation", "prenode": "pre-node", "postvalidator": "post-validator"}
KNOWN_HOOKS = ("prep.load-approved-context", "prenode.pin-snapshot-base",
               "postvalidator.assert-scope")
DEFAULT_RETRY = {"max_attempts": 0}


class RoleGraphFieldsError(ValueError):
    """A role's graph frontmatter is unknown, ill-ordered or malformed (a build failure)."""


def fail_fields(message: str) -> None:
    """Raise RoleGraphFieldsError (single raise site)."""
    raise RoleGraphFieldsError(message)


def _rank(hook_id: str) -> int:
    """Position of the hook's phase in the required declaration order."""
    return list(HOOK_PHASES).index(hook_id.partition(".")[0])


def _check_hooks(role: str, hooks: Any) -> list[str]:
    """Return the declared hook ids, refusing unknown ids and ids out of phase order.

    Args:
        role: The role id (named in any build error).
        hooks: The raw ``graph_hooks`` frontmatter value.

    Returns:
        list[str]: The declared hook ids, in declared order.
    """
    if not isinstance(hooks, list) or not all(isinstance(h, str) for h in hooks):
        fail_fields(f"role '{role}': graph_hooks must be a list of hook ids")
    phases = list(HOOK_PHASES.values())
    previous = None
    for hook_id in hooks:
        if hook_id not in KNOWN_HOOKS:
            fail_fields(f"role '{role}': unknown hook id '{hook_id}' in graph_hooks")
        if previous and _rank(previous) > _rank(hook_id):
            fail_fields(f"role '{role}': hook id '{previous}' is out of order in graph_hooks: "
                        f"it is declared before '{hook_id}' (declare {' then '.join(phases)})")
        previous = hook_id
    return list(hooks)


#: Template declarations the runtime derives a role's rights from, under their own names.
DECLARATIONS = ("tools", "skills", "spawn_allowlist", "pre_flight_reads", "inputs", "outputs",
                "mutates", "visibility", "signoff")


def compile_declarations(frontmatter: dict[str, Any]) -> dict[str, Any]:
    """Copy the role's declared rights fields unchanged; an undeclared field stays absent.

    Args:
        frontmatter: The role template's parsed frontmatter.

    Returns:
        dict: Each declared field under its frontmatter key name.
    """
    return {key: frontmatter[key] for key in DECLARATIONS if key in frontmatter}


def compile_graph_fields(role: str, frontmatter: dict[str, Any]) -> dict[str, Any]:
    """Compile one role's catalog graph fields from its template frontmatter.

    Args:
        role: The role id (named in any build error).
        frontmatter: The role template's parsed frontmatter.

    Returns:
        dict: ``hooks``, ``prerequisites`` and ``retry`` (the empty defaults when undeclared).

    Raises:
        RoleGraphFieldsError: If a hook id is unknown or out of order, or a field is malformed.
    """
    prerequisites = frontmatter.get("graph_prerequisites", [])
    retry = frontmatter.get("graph_retry", DEFAULT_RETRY)
    if not isinstance(prerequisites, list) or not all(isinstance(p, str) for p in prerequisites):
        fail_fields(f"role '{role}': graph_prerequisites must be a list of strings")
    attempts = retry.get("max_attempts") if isinstance(retry, dict) else None
    if type(attempts) is not int or attempts < 0:
        fail_fields(f"role '{role}': graph_retry must be {{max_attempts: <non-negative int>}}")
    return {"hooks": _check_hooks(role, frontmatter.get("graph_hooks", [])),
            "prerequisites": list(prerequisites), "retry": {"max_attempts": attempts}}
