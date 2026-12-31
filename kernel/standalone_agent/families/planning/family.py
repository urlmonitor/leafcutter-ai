"""
MODULE: kernel.standalone_agent.families.planning.family
GOAL: The planning family's admission, provider inputs, checks and publication.
BUSINESS CONTEXT: DK-700a-5-x. Eight planning roles share one path; a role is its profile and
    three functions: what it reads, what its answer must satisfy, and the offline stand-in.
ARCHITECTURE: Called only by kernel.standalone_agent.runner. The whole answer is checked
    before any folder is created. Publication first refuses a passed time limit or sources
    that changed during the run, then is kernel.standalone_agent.output.write_tree, all or
    nothing.
"""

# criterion: DK-900d-2-vi
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
import json
from pathlib import Path
from time import monotonic
from typing import Any, NamedTuple

from kernel.contracts.base import canonical_json, sha256_hex
from kernel.standalone_agent import output, schemas
from kernel.standalone_agent.errors import (
    OutputRejectedError, fail_admission, fail_output_rejected,
)
from kernel.standalone_agent.families.admitted import AdmittedRun, Assignment, Candidate
from kernel.standalone_agent.families.build_paths import is_permitted, is_plain_relative
from kernel.standalone_agent.families.planning import (
    decisions, design, enrich_answer, guard, records, truth, truth_checks,
)
from kernel.standalone_agent.families.planning.case import FieldsForm, Gathering, PlanningCase
from kernel.standalone_agent.families.planning.design_fields import answer as design_answer
from kernel.standalone_agent.families.profiles import RoleProfile
from kernel.standalone_agent.families.review import breaker, reviewer
from kernel.standalone_agent.families.sources import Sources
from kernel.standalone_agent.invocation import new_invocation
from kernel.standalone_agent.read_budget import ReadLedger

__all__ = ["EXTRA_SCHEMAS", "STAGES", "admit", "check", "provider_inputs", "publish"]

#: Installed schemas this family needs beyond its output and the receipt.
EXTRA_SCHEMAS = ("ac-store", "mock-data", "mockup", "flow")
_COMMON_FIELDS = frozenset({"role", "goal", "role_policy", "limits"})


class Stage(NamedTuple):
    """One role's functions."""

    gather: Callable[[Gathering], PlanningCase]
    check: Callable[[Any, Any], list[str] | None]
    """Takes the admitted run and the decision (decision roles) or the proposed files; may
    return anomalies to report with the run."""
    stand_in: Callable[[PlanningCase], Any]
    note: str = ""
    """Added to the live protocol frame."""
    recheck: Callable[[Any], None] | None = None
    """Takes the admitted run before publication; refuses when what it judged has changed."""
    form: FieldsForm | None = None
    """For a role that answers with field contents; every other role returns file texts."""


STAGES: dict[str, Stage] = {
    "triage": Stage(decisions.gather_triage, decisions.check_triage, decisions.stand_in_triage),
    "classify": Stage(
        decisions.gather_classify, decisions.check_classify, decisions.stand_in_classify),
    "dataset": Stage(truth.gather_dataset, truth_checks.check_dataset, truth.stand_in_dataset),
    "mockup": Stage(truth.gather_mockup, truth_checks.check_mockup, truth.stand_in_mockup),
    "flow": Stage(truth.gather_flow, truth_checks.check_flow, truth.stand_in_flow),
    "features": Stage(records.gather_features, records.check_features, records.stand_in_features,
                      records.NOTE),
    "enrich": Stage(records.gather_enrich, records.check_enrich, records.stand_in_enrich,
                    form=enrich_answer.FORM),
    "design": Stage(design.gather_design, design.check_design, design.stand_in_design,
                    form=design_answer.FORM),
    "review": Stage(reviewer.gather_review, reviewer.check_review, reviewer.stand_in_review,
                    reviewer.NOTE, reviewer.recheck_review),
    "break": Stage(breaker.gather_breaker, breaker.check_breaker, breaker.stand_in_breaker,
                   breaker.NOTE),
}


def _inputs(request: Assignment, profile: RoleProfile) -> dict[str, Any]:
    """Exactly the input fields the role's profile names."""
    given = {key: value for key, value in dict(request).items() if key not in _COMMON_FIELDS}
    missing = sorted(set(profile.inputs) - set(given))
    extra = sorted(set(given) - set(profile.inputs) - set(profile.optional))
    if missing or extra:
        fail_admission(
            f"Role {request['role']} takes exactly {', '.join(profile.inputs)}"
            f"{''.join(f', optionally {name}' for name in profile.optional)}; "
            f"missing: {', '.join(missing) or 'none'}; not taken: {', '.join(extra) or 'none'}")
    if "request" in given and not str(given["request"]).strip():
        fail_admission("A non-empty request is required")
    return given


def admit(
    request: Assignment, profile: RoleProfile, *, workspace: Path, install_root: Path,
    output_target: Path,
) -> tuple[PlanningCase, Any, dict[str, Any]]:
    """Read and check every source of one planning assignment.

    Args:
        request: The schema-validated outer assignment.
        profile: The planning role's profile.
        workspace: The resolved consumer workspace.
        install_root: The resolved install root.
        output_target: The resolved output directory.

    Returns:
        tuple: The case the author and the checks see, the one invocation and no catalog
            document.

    Raises:
        AdmissionError: If an input, an upstream result or a handoff does not hold, a path is
            not permitted or the reads exceed the budget.
    """
    inputs = _inputs(request, profile)
    payload = {"role": request["role"], **inputs}
    schemas.validate_against(install_root, profile.input_schema, payload)
    if output_target == workspace:
        fail_admission("The output directory must not be the workspace root")
    ledger = ReadLedger(limit=int(request["limits"]["reads"]))
    sources = Sources(workspace, list(request["role_policy"]["read_roots"]), ledger)
    listed = guard.listing(workspace)
    gathered = STAGES[profile.stage].gather(Gathering(
        request["role"], inputs, sources, install_root, profile.handoff_from))
    shown = json.loads(json.dumps(gathered.evidence, default=str))
    case = replace(gathered, facts={**gathered.facts, "guard": (sources, listed)},
                   source_hash="sha256:" + sha256_hex(canonical_json(shown)))
    invocation = new_invocation(
        profile.capability_id, profile.schema_id(profile.input_schema), payload)
    return case, invocation, {}


def provider_inputs(admitted: AdmittedRun) -> tuple[Any, ...]:
    """Return the planning family's arguments of run_provider; last, the schema of the answer."""
    form = STAGES[admitted.profile.stage].form
    answer = form.shape(admitted.schemas) if form else admitted.schemas[admitted.profile.output_schema]
    return (admitted.detail, admitted.live_context, answer)


def _check_destination(admitted: AdmittedRun, name: str) -> None:
    """The name and where it lands are plainly written and outside every protected place."""
    if not is_plain_relative(name):
        fail_output_rejected(f"Forbidden proposal path: {name!r}")
    destination = (admitted.output_target.relative_to(admitted.workspace) / name).as_posix()
    if not is_permitted(admitted.workspace, destination):
        fail_output_rejected(f"Forbidden destination: {destination!r}")


def _check_content(stage: Stage, admitted: AdmittedRun, files: dict[str, Any],
                   payload: dict[str, Any] | None = None) -> list[str] | None:
    """Run the role's own check; a refusal of it is about what the files hold, unless it says not."""
    try:
        return stage.check(admitted, files)
    except OutputRejectedError as exc:
        if exc.content_findings is None:  # "" is a check that did not complete (validators)
            exc.content_findings = str(exc) or "the files were refused"
        if exc.unsettled is not None:  # a person is shown the notes with the files
            exc.unsettled["anomalies"] = (payload or {}).get("anomalies") or []
        raise


def check(admitted: AdmittedRun, candidate: Candidate, result_files: list[str]) -> None:
    """Check the whole answer before any write.

    Raises:
        OutputRejectedError: If a role that only decides proposes a file, the manifest
            disagrees with the files, a path is not permitted or the role's own rules fail;
            only the last carries content_findings.
    """
    stage = STAGES[admitted.profile.stage]
    files = {item.filename: item.data for item in candidate.proposals}
    if admitted.profile.decision_file:
        if files:
            fail_output_rejected(f"This role may not propose files: {', '.join(sorted(files))}")
        _check_destination(admitted, admitted.profile.decision_file)
        stage.check(admitted, candidate.result.output_payload)
        return
    if sorted(result_files) != sorted(files):
        fail_output_rejected("The result and the proposed files disagree")
    for name, text in files.items():
        _check_destination(admitted, name)
        if not isinstance(text, str):
            fail_output_rejected(f"Proposal {name} has no text")
    payload = candidate.result.output_payload
    anomalies = _check_content(stage, admitted, files, payload)
    if anomalies and payload is not None:
        payload["anomalies"] = [*anomalies]


def publish(admitted: AdmittedRun, candidate: Candidate, result_files: list[str]) -> None:
    """Publish the checked files, or the decision the runner writes, all or nothing.

    Raises:
        OutputRejectedError: If the time limit passed, a source changed during the run or the
            files cannot be published.
    """
    if monotonic() - admitted.started >= admitted.request["limits"]["seconds"]:
        fail_output_rejected("Assignment time limit exceeded before publication")
    guard.check_unchanged(*admitted.detail.facts["guard"])
    recheck = STAGES[admitted.profile.stage].recheck
    if recheck:
        recheck(admitted)
    if admitted.profile.decision_file:
        decision = json.dumps(candidate.result.output_payload, indent=2) + "\n"
        texts = {admitted.profile.decision_file: decision}
    else:
        texts = {item.filename: item.data for item in candidate.proposals}
    output.write_tree(admitted.output_target, {name: texts[name] for name in result_files})


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [python-coder]: A refusal a person can settle keeps the notes. (#DK-900d-1-viii)
# - 2026-12-24 21:00 [python-coder]: New module. The third role family. (#DK-700a-5-x)
# - 2026-12-24 23:00 [python-coder]: Rechecks sources and time before publishing; optional
#   inputs and reported anomalies. (#DK-700a-5-x)
# - 2026-12-25 [python-coder]: The two review roles are stages here; a stage may add to the
#   live frame and recheck before publication. (#DK-700a-5)
# - 2026-12-29 [python-coder]: The product-owner's live call says which levels it writes.
#   (#DK-900d-1-v)
# - 2026-12-29 [python-coder]: A refusal by the check of a file-proposing role carries
#   content_findings; destination, manifest and publication refusals do not. (#DK-900b-2-vii)
# - 2026-12-30 [python-coder]: Nor does a check that could not be completed. (#DK-900b-2-vii)
# - 2026-12-30 [python-coder]: A stage may name its own form of answer. (#DK-900d-2-v)
# - 2026-12-30 [python-coder]: The it-po's stage answers with field contents. (#DK-900d-2-vi)
# ====================================================================
