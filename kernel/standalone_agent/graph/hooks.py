"""
MODULE: kernel.standalone_agent.graph.hooks
GOAL: Declare and admit the optional hooks a role's graph may run around the single provider
    call, so a caller can only ever attach callables that are registered, permitted and ordered
    — never a shell command, a path or a dynamic import target.
BUSINESS CONTEXT: DK-700f-4-ii/-iii/-iv (ADR-083 Decision 5). A graph configuration lists hook
    ids; each id must resolve in the trusted callable registry the host supplies, must not repeat,
    must include every mandatory hook, and is admitted only when both the effective caller and
    the invocation hold the hook's right. A refused configuration never starts a provider.
ARCHITECTURE: resolve_hooks() is pure (no I/O, no import of anything named by the caller): it
    only looks ids up in the registry dict it is given. It reports every defect in one
    GraphConfigurationError (an AdmissionError, so the launcher maps it to exit code 2) and
    returns the admitted hook ids grouped by phase in PHASES order, declared order kept within
    a phase. kernel.standalone_agent.graph.factory runs the returned hooks.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import NoReturn

from kernel.contracts.capability import CapabilityResult
from kernel.standalone_agent.errors import AdmissionError

#: Hook phases in the order they fire around the single provider call.
PHASES = ("preparation", "pre-node", "post-validator")

#: The right a hook needs by default; both the caller and the invocation must hold it.
DEFAULT_RIGHT = "register-trusted-hook"

# A registered hook id is a dotted identifier such as ``prep.load-approved-context``.
_HOOK_ID = re.compile(r"[a-z0-9][a-z0-9_-]*(\.[a-z0-9][a-z0-9_-]*)+")


@dataclass
class HookContext:
    """What a hook (or an injected specialist) is given: the run, never the registry."""

    role: str
    assignment: dict
    output_dir: Path
    candidate: CapabilityResult | None = None
    proposals: list = field(default_factory=list)
    """The candidate's private proposed files (empty before the provider call)."""


class HookRejection(Exception):  # noqa: N818 - public name pinned by the DK-700f-4 contract
    """Raised by a post-validator hook to reject the candidate (nothing is published)."""


@dataclass(frozen=True)
class TrustedHook:
    """One registry entry: the phase it runs in, its callable, and the right it needs."""

    phase: str
    func: Callable[[HookContext], object]
    right: str | None = DEFAULT_RIGHT


@dataclass
class GraphConfiguration:
    """The caller's declared configuration: ordered hook ids and any attempted disables."""

    hooks: list[str] = field(default_factory=list)
    disable: list[str] = field(default_factory=list)


class GraphConfigurationError(AdmissionError):
    """A graph configuration was refused before any provider call (exit code 2)."""


def fail_configuration(problems: list[str]) -> NoReturn:
    """Raise one GraphConfigurationError naming every offending hook and its cause.

    Args:
        problems: The collected human-readable defects (never empty).
    """
    raise GraphConfigurationError("Graph configuration refused: " + "; ".join(problems)
                                  + ". No provider started.")


def _check_hook(
    hook_id: object, registry: Mapping[str, TrustedHook], rights: Mapping[str, Collection[str]],
) -> list[str]:
    """Defects of one declared hook id: form, registry resolution, phase and rights.

    Args:
        hook_id: The declared id (any type; a non-string is a defect).
        registry: The trusted callable registry.
        rights: Holder name -> rights that holder has (each must include the hook's right).

    Returns:
        list[str]: The defects found (empty when the hook is admissible).
    """
    if not isinstance(hook_id, str) or not _HOOK_ID.fullmatch(hook_id):
        return [f"hook '{hook_id}' is not a registered dotted identifier "
                "(shell commands, filenames, paths and import targets are refused)"]
    hook = registry.get(hook_id)
    if hook is None:
        return [f"hook '{hook_id}' does not resolve in the trusted callable registry"]
    if hook.phase not in PHASES:
        return [f"hook '{hook_id}' declares unknown phase '{hook.phase}'"]
    if hook.right is None:
        return []
    return [f"hook '{hook_id}' needs the right '{hook.right}', which the {holder} does not hold"
            for holder, held in rights.items() if hook.right not in held]


def _check_mandatory(hooks: list[str], disable: list[str], mandatory: Collection[str]) -> list[str]:
    """Defects for mandatory hooks the caller disabled or left out.

    Args:
        hooks: The declared hook ids.
        disable: The ids the caller tried to disable.
        mandatory: The template-declared hook ids that must stay.

    Returns:
        list[str]: The defects found.
    """
    problems = []
    for hook_id in mandatory:
        if hook_id in disable:
            problems.append(f"mandatory hook '{hook_id}' cannot be disabled by the caller")
        elif hook_id not in hooks:
            problems.append(f"mandatory hook '{hook_id}' is missing from the configuration")
    return problems


def resolve_hooks(
    config: GraphConfiguration, registry: Mapping[str, TrustedHook], *,
    caller_rights: Collection[str], grant: Collection[str], mandatory: Collection[str] = (),
) -> list[str]:
    """Admit a configuration's hooks, or refuse all its defects at once.

    Keyword-only: ``caller_rights`` are the rights the effective caller holds, ``grant`` the
    rights the invocation holds (a hook needs both to include its right), and ``mandatory``
    the hook ids the template declares and the caller cannot remove.

    Args:
        config: The caller's declared hooks and any attempted disables.
        registry: The trusted callable registry; the only place a hook id can resolve.

    Returns:
        list[str]: The admitted hook ids grouped by phase in PHASES order.

    Raises:
        GraphConfigurationError: If any hook is unresolved, repeated, un-permitted or a mandatory
            hook is missing or disabled.
    """
    rights = {"effective caller": caller_rights, "invocation": grant}
    problems = _check_mandatory(config.hooks, config.disable, mandatory)
    kept: list[str] = []
    for hook_id in config.hooks:
        if hook_id in mandatory or hook_id not in config.disable:
            if hook_id in kept:
                problems.append(f"duplicate hook '{hook_id}'")
                continue
            problems.extend(_check_hook(hook_id, registry, rights))
            kept.append(hook_id)
    if problems:
        fail_configuration(problems)
    return [hook_id for phase in PHASES for hook_id in kept if registry[hook_id].phase == phase]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-22 12:00 [python-coder]: HookContext carries the private proposals so a lint
#   hook can stage them. (#DK-700f-5)
# ====================================================================
