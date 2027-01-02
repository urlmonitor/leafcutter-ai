"""
MODULE: kernel.standalone_agent.runner
GOAL: Run exactly one installed specialist from a single explicitly supplied assignment:
    admit it, invoke one specialist through the one versioned contract, and publish only the
    files that validate — no scheduler, no LangGraph service, no context preparation or
    retrieval. Live Claude Code execution requires explicit provider selection.
BUSINESS CONTEXT: DK-700a-1 through DK-700a-4, DK-700f-2 and DK-700a-2-ii. The caller
    identity, consumer workspace and role selection come from the invocation (CLI or direct
    call), never as new fields added to the supplied assignment.
ARCHITECTURE: The one Python API this package exposes: run_assignment(). The stages are the
    same for every role; the role's profile (kernel.standalone_agent.families.profiles) selects a family
    module (ba_family, build_family, planning.family) for admission, provider inputs, checks and publication.
    Effective rights are computed at admission and again around the provider call and the
    publication. Every step raises a
    typed StandaloneAgentError subclass (AdmissionError / ProviderUnavailableError /
    OutputRejectedError) the CLI surface maps to its fixed exit codes; nothing is written to
    output_dir, and no provider starts, until the step responsible for it is reached.
"""

from __future__ import annotations

import logging
from pathlib import Path
from time import monotonic
from types import ModuleType
from typing import Any, cast

import jsonschema

from kernel.contracts.capability import CapabilityResult, RequestedModel
from kernel.contracts.work import CapabilityInvocation
from kernel.standalone_agent import catalog, schemas
from kernel.standalone_agent.families import ba_family, build_family
from kernel.standalone_agent.families.planning import family as planning_family
from kernel.standalone_agent.families.admitted import AdmittedRun, Assignment, Candidate
from kernel.standalone_agent.ba.claude import LiveContext
from kernel.standalone_agent.effective_rights import role_rights
from kernel.standalone_agent.errors import (
    AdmissionError, fail_admission, fail_answer_incomplete, fail_output_rejected,
    usage_kept,
)
from kernel.standalone_agent.paths import resolve_output_target
from kernel.standalone_agent.families.profiles import PROFILES
from kernel.standalone_agent.providers import Allowance, run_provider

__all__ = [
    "SUPPORTED_ROLES", "AdmittedRun", "Candidate", "admit_assignment", "produce_candidate",
    "proposal_files", "publish_candidate", "run_assignment", "validate_candidate",
]

logger = logging.getLogger(__name__)

#: Roles this build actually ships a specialist for.
SUPPORTED_ROLES = tuple(PROFILES)

_FAMILIES: dict[str, ModuleType] = {
    "ba": ba_family, "build": build_family, "planning": planning_family,
}


def proposal_files(result: CapabilityResult, role: str = "business-analyst") -> list[str]:
    """Narrow the kernel's opaque JSON to the role's nonempty proposal list.

    A role that only decides lists no file: the runner writes its one decision file.
    """
    profile = PROFILES[role]
    if profile.decision_file:
        return [profile.decision_file]
    files = (result.output_payload or {}).get(profile.files_key)
    if not isinstance(files, list) or not files or not all(isinstance(item, str) for item in files):
        fail_output_rejected("Expected a list of proposal filenames")
    return cast(list[str], files)


def _admit_role(role: object, install_root: Path) -> tuple[str, dict[str, Any]]:
    """Discover the requested role before validating a specialist-specific assignment.

    Returns:
        tuple[str, dict]: The role's own installed, raw instructions text (frontmatter
            included; a live provider strips it) and its catalog entry.
    """
    if not isinstance(role, str) or not role:
        fail_admission("A role name is required. No provider started.")
    roles = catalog.load_catalog(install_root)["roles"]
    if role not in roles:
        fail_admission(f"Unknown role '{role}'. No provider started.")
    if role not in SUPPORTED_ROLES:
        fail_admission(
            f"Role '{role}' is recognized but has no runnable specialist in this build. "
            "No provider started."
        )
    text = schemas.load_role_definition(install_root, role, relative=roles[role]["compiled_prompt"])
    return text, roles[role]


def admit_assignment(
    assignment: dict[str, object], *, workspace: Path, install_root: Path, output_dir: Path,
    provider: str = "scripted", model: RequestedModel | None = None,
) -> AdmittedRun:
    """Admit one assignment: every check that must pass before any provider starts.

    Args:
        assignment: The parsed outer assignment (see run_assignment).
        workspace: The consumer workspace root the run is confined to.
        install_root: The deployed .leafcutter install root.
        output_dir: The directory the run is permitted to publish into.
        provider: The selected backend, one source of the effective rights.
        model: The model a live provider is asked for; None asks for none.

    Returns:
        AdmittedRun: The resolved invocation, context and schemas for the later stages.

    Raises:
        AdmissionError: If the assignment, role, a right or a prerequisite is invalid.
        OutputRejectedError: If the output destination is invalid.
    """
    started = monotonic()
    workspace = workspace.resolve()
    install_root = install_root.resolve()
    resolved_output = resolve_output_target(workspace, str(output_dir))

    # Each role has its own assignment schema. Discover and reject unavailable
    # specialists before applying that role's narrower contract.
    role = assignment.get("role") if isinstance(assignment, dict) else None
    role_text, entry = _admit_role(role, install_root)
    profile = PROFILES[cast(str, role)]
    family = _FAMILIES[profile.family]
    schemas.validate_against(install_root, profile.assignment_schema, assignment)
    request = cast(Assignment, assignment)
    if not request["goal"].strip():
        fail_admission("A non-empty goal is required")
    if "required_rule" in assignment:
        fail_admission("Additional rule resolution is unavailable in supplied-input mode")
    role_rights(entry, request["role_policy"], provider, profile.rights)
    loaded = {name: schemas.load_schema(install_root, name)
              for name in (profile.output_schema, "cli-result", *family.EXTRA_SCHEMAS)}

    detail, invocation, documents = family.admit(
        request, profile, workspace=workspace, install_root=install_root,
        output_target=resolved_output)

    if monotonic() - started >= request["limits"]["seconds"]:
        fail_admission("Assignment time limit exceeded before invocation")
    live_context = LiveContext(
        goal=request["goal"], role=role_text, catalog=documents,
        seconds=request["limits"]["seconds"] - (monotonic() - started),
        tokens=int(request["limits"]["tokens"]), model=model,
    )
    return AdmittedRun(
        request=request, profile=profile, entry=entry, invocation=invocation, detail=detail,
        live_context=live_context, output_target=resolved_output, workspace=workspace,
        install_root=install_root, schemas=loaded,
        started=started,
    )


def _check_rights(admitted: AdmittedRun, provider: str) -> None:
    """Check the rights again, against the declarations installed right now."""
    roles = catalog.load_catalog(admitted.install_root)["roles"]
    entry = roles.get(admitted.request["role"], {})
    role_rights(entry, admitted.request["role_policy"], provider, admitted.profile.rights)


def produce_candidate(
    admitted: AdmittedRun, provider: str, allowance: Allowance | None = None,
) -> Candidate:
    """Run the one provider call and return its private candidate (nothing is published).

    Raises:
        ContextAllowanceExceeded: If the complete prompt is over `allowance`; nothing is called.
    """
    _check_rights(admitted, provider)
    inputs = _FAMILIES[admitted.profile.family].provider_inputs(admitted)
    result, proposals = run_provider(
        provider, admitted.invocation, *inputs, allowance=allowance)
    return Candidate(result, proposals)


def validate_candidate(admitted: AdmittedRun, candidate: Candidate, provider: str) -> list[str]:
    """Check the candidate's result and manifest; return the proposal filenames to publish.

    Args:
        admitted: The admitted run (invocation, schemas, time budget).
        candidate: The provider's private candidate.
        provider: The provider name recorded in the receipt.

    Returns:
        list[str]: The validated proposal filenames to publish.

    Raises:
        OutputRejectedError: If the time limit passed or the result, manifest, receipt or a
            proposed file is invalid.
    """
    family = _FAMILIES[admitted.profile.family]
    with usage_kept(candidate.result.usage):
        result = candidate.result
        if monotonic() - admitted.started >= admitted.request["limits"]["seconds"]:
            fail_output_rejected("Assignment time limit exceeded")
        if result.invocation_id != admitted.invocation.id or result.status.value != "completed":
            fail_output_rejected("Expected a completed result for this invocation")
        try:
            jsonschema.validate(result.output_payload, admitted.schemas[admitted.profile.output_schema])
            result_files = proposal_files(result, admitted.request["role"])
            jsonschema.validate({"status": "completed", "provider": provider,
                                 "files": result_files, "error": None}, admitted.schemas["cli-result"])
        except jsonschema.ValidationError as exc:
            message = f"Invalid output manifest or receipt: {exc.message}"
            if exc.validator in (*getattr(family, "INCOMPLETE_RULES", ()),
                                 *admitted.profile.incomplete_rules):
                fail_answer_incomplete(message)
            fail_output_rejected(message)
        except RecursionError:
            fail_output_rejected("The output is nested too deeply to check")
        family.check(admitted, candidate, result_files)
        return result_files


def publish_candidate(admitted: AdmittedRun, candidate: Candidate, result_files: list[str]) -> None:
    """Publish the validated batch atomically (the only externally visible write).

    Raises:
        OutputRejectedError: If the rights were revoked since the provider was started, or
            the batch cannot be published.
    """
    try:
        _check_rights(admitted, str(candidate.result.diagnostics.get("provider", "")))
    except AdmissionError as exc:
        logger.warning("Rights changed during the run: %s", exc)
        fail_output_rejected(
            "The role's rights were revoked during the run; the proposal was not published")
    with usage_kept(candidate.result.usage):
        _FAMILIES[admitted.profile.family].publish(admitted, candidate, result_files)


def run_assignment(
    assignment: dict[str, object], *, workspace: Path, install_root: Path,
    output_dir: Path, provider: str = "scripted", allowance: Allowance | None = None,
    model: RequestedModel | None = None,
) -> tuple[CapabilityInvocation, CapabilityResult]:
    """Admit, run and publish exactly one specialist invocation.

    Args:
        assignment: The parsed outer assignment of the named role (goal, role inputs,
            role_policy, limits) — caller identity, workspace and role selection come from the
            invocation surface, never from new fields added here.
        workspace: The consumer workspace root the run is confined to.
        install_root: The deployed .leafcutter install root (schemas, agent definitions).
        output_dir: The directory the run is permitted to write validated proposals into.
        provider: The selected backend ('scripted' or 'claude').
        allowance: The caller's limit on the complete prompt; None checks nothing.
        model: The model a live provider is asked for; None asks for none.

    Returns:
        tuple[CapabilityInvocation, CapabilityResult]: The one validated invocation and its
            completed result. The validated proposals are already written under output_dir.

    Raises:
        AdmissionError: If the assignment, role or a required prerequisite is invalid.
        ProviderUnavailableError: If the selected provider cannot run.
        OutputRejectedError: If the output destination or a proposed file is invalid.
        ContextAllowanceExceeded: If the complete prompt is over `allowance`.
    """
    admitted = admit_assignment(assignment, workspace=workspace, install_root=install_root,
                                output_dir=output_dir, provider=provider, model=model)
    candidate = produce_candidate(admitted, provider, allowance)
    publish_candidate(admitted, candidate, validate_candidate(admitted, candidate, provider))
    return admitted.invocation, candidate.result


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: A caller's model choice reaches the live context. (#DK-900b-2-ii) (#DK-900b-2-iii)
# - 2026-12-22 [python-coder]: Split run_assignment into admit_assignment /
#   produce_candidate / validate_candidate / publish_candidate (run_assignment
#   composes them unchanged) so the generic graph factory can run hooks around
#   the single provider call and inspect the private candidate before the one
#   publication. (#DK-700f-4)
# - 2026-12-21 09:00 [python-coder]: Role admission now checks the
#   build-generated catalog (kernel.standalone_agent.catalog.load_catalog)
#   before applying the hardcoded SUPPORTED_ROLES membership check, so a
#   role the catalog has never heard of is refused with a distinct
#   "unknown role" message, while a role the catalog recognizes but this
#   build has no runnable specialist for shares one generic
#   "recognized but unavailable" template across every such role.
#   (#DK-700a-5-i)
# - 2026-12-21 [python-coder]: _admit_role now returns the role's own raw
#   installed text (kernel.standalone_agent.schemas.load_role_definition),
#   and run_assignment resolves the mock_data document once and builds a
#   LiveContext (goal, role text, catalog, remaining seconds, tokens) passed
#   to run_provider — the only new material a live Claude Code run needs
#   beyond what the scripted provider already used. (#DK-700a-2-ii)
# - 2026-12-24 12:04 [python-coder]: Stages are role-independent; role differences come from
#   profiles and family modules, and effective rights are computed around each stage.
#   (#DK-700a-5-vii, #DK-700a-5-xi)
# - 2026-12-24 21:00 [python-coder]: Added the planning family; required rights come from the
#   profile. (#DK-700a-5-x)
# - 2026-12-24 21:00 [python-coder]: A revocation found at publication is a rejected output,
#   because the provider had already run. (#DK-700a-5-vii)
# - 2026-12-25 [python-coder]: A caller's allowance is passed to the provider call. (#DK-900b-2-i)
# - 2026-12-25 18:00 [python-coder]: A refused candidate keeps its usage. (#DK-900b-1)
# - 2026-12-31 [python-coder]: A build answer without a required part is refused as incomplete.
#   (#DK-900b-2-ix)
# - 2027-01-02 [python-coder]: Which broken rules make an answer incomplete can depend on the role.
#   (#DK-900b-1-xix)
# ====================================================================
