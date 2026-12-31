"""
MODULE: kernel.graphs.run_list.steps
GOAL: The steps of the planning and build routes as a person follows them, which graph node
    belongs to which step, and how a step list changes while the run goes on.
BUSINESS CONTEXT: BO-4600f-1. The total is the number of steps on the path the run is on; a
    skipped step counts as finished and a step that has not started never does.
ARCHITECTURE: Data and pure functions over RunStep lists. A step a route asks only sometimes
    (a gate after red tests) joins the list when the run enters it.
"""

from __future__ import annotations

from collections.abc import Sequence

from kernel.contracts.enums import RunStatus
from kernel.persistence.run_view_fields import ActorWord, RunStep, StepStatus

_CODE: ActorWord = "deterministic"
_LLM: ActorWord = "llm"
_HUMAN: ActorWord = "human"
_ACTIVE = ("running", "waiting_human", "waiting_host")

_STAGE_WORDS = {
    "mockdata": "the mock data", "mockup": "the mockups", "flow": "the flow",
    "po": "the goals and features", "ba": "the behaviour", "itpo": "the technical details",
    "test_design": "the test design",
}
_DEFAULT_STAGES = ("po", "ba", "itpo", "test_design")
_LAST_STAGE = "test_design"

_STEPS: dict[str, tuple[str, ActorWord]] = {
    "start_run": ("Prepare the run", _CODE),
    "triage": ("Classify the request", _LLM),
    "classify": ("Decide which design artifacts are needed", _LLM),
    "gate_covered": ("Decide on a request that is already covered", _HUMAN),
    "design_prepass": ("Collect the facts for the test design", _CODE),
    "approve_acs": ("Approve the requirements", _CODE),
    "assemble_context": ("Claim the requirement", _CODE),
    "write_failing_tests": ("Write the failing tests", _LLM),
    "red_gate": ("Check that the tests fail", _CODE),
    "red_decision": ("Decide on the red test check", _HUMAN),
    "implement": ("Implement the change", _LLM),
    "green_gate": ("Check that the tests pass", _CODE),
    "code_decision": ("Decide on the failed check", _HUMAN),
    "review": ("Review the change", _LLM),
    "changelog_entry": ("Write the changelog entry", _CODE),
    "stage_knowledge": ("Save what was learned", _CODE),
    "prepare_wrong_versions": ("Prepare planted mistakes for the tests", _LLM),
    "wrong_version_check": ("Check that the tests catch the planted mistakes", _CODE),
    "mark_done": ("Mark the requirement done", _CODE),
    "commit": ("Commit the change", _CODE),
    "catch_up_with_main": ("Catch up with main", _CODE),
    "push": ("Push and open the pull request", _CODE),
    "watch_merge": ("Watch the pull request until its checks have finished", _CODE),
    "merge_decision": ("Decide whether to merge", _HUMAN),
    "merge_pull_request": ("Merge the pull request or leave it open", _CODE),
}
_BUILD = (
    "assemble_context", "write_failing_tests", "red_gate", "implement", "green_gate", "review",
    "changelog_entry", "stage_knowledge", "prepare_wrong_versions", "wrong_version_check",
    "mark_done", "commit", "catch_up_with_main", "push", "watch_merge")

#: A page has no tests (BO-3500e-3): the steps its run leaves out, and what its check is called.
_NO_PAGE_STEPS = ("write_failing_tests", "red_gate", "prepare_wrong_versions",
                  "wrong_version_check")
_PAGE_CHECK = "Check the page"

#: Graph functions that are not a step of their own: function -> step.
_JOINED = {
    "route": "triage", "choose_stages": "classify", "approve": "approve_acs",
    "open_red_gate": "red_decision", "open_code_gate": "code_decision",
    "open_merge": "merge_decision"}
_STAGED = {"author": "author", "check": "check", "open_gate": "gate", "gate": "gate",
           "save": "save"}
#: Functions after which their step is not finished yet: a later one of the same step is.
_NOT_LAST = ("triage", "classify", "open_gate", "open_red_gate", "open_code_gate",
             "open_merge")


def step_id(function: str, stage: str | None = None) -> str | None:
    """Return the step a graph function belongs to; None for one that is no step."""
    if function == "cancel_run":
        return None
    if stage and function in _STAGED:
        return f"{_STAGED[function]}_{stage}"
    return _JOINED.get(function, function)


def finishes(function: str) -> bool:
    """Say whether the step is finished when this function returns."""
    return function not in _NOT_LAST


def _step(name: str) -> RunStep:
    """Return the pending step of this id."""
    if name in _STEPS:
        label, actor = _STEPS[name]
    else:
        verb, stage = name.split("_", 1)
        words = _STAGE_WORDS[stage]
        staged: dict[str, tuple[str, ActorWord]] = {
            "author": (f"Draft {words}", _LLM), "check": (f"Check {words}", _CODE),
            "gate": (f"Review {words}", _HUMAN), "save": (f"Save {words}", _CODE)}
        label, actor = staged[verb]
    return RunStep(id=name, label=label, actor_kind=actor)


def _stage_steps(stages: Sequence[str]) -> list[RunStep]:
    """Return the steps of the authoring stages, in order."""
    names: list[str] = []
    for stage in stages:
        ids = [f"{verb}_{stage}" for verb in ("author", "check", "gate", "save")]
        if stage == _LAST_STAGE:
            ids = ["design_prepass", *ids[:3], "approve_acs", ids[3]]
        names += ids
    return [_step(name) for name in names]


def _page_steps() -> list[RunStep]:
    """Return the steps of a build run that writes a documentation page."""
    steps = [_step(name) for name in _BUILD if name not in _NO_PAGE_STEPS]
    return [step.model_copy(update={"label": _PAGE_CHECK}) if step.id == "green_gate" else step
            for step in steps]


def default_path(first_function: str, *, page: bool = False) -> list[RunStep] | None:
    """Return the default path of the route that starts with this function, else None.

    Args:
        first_function: The name of the route's first graph function.
        page: Whether the build run writes a documentation page instead of tested code.
    """
    if first_function == "start_run":
        head = [_step(name) for name in ("start_run", "triage", "classify")]
        return head + _stage_steps(_DEFAULT_STAGES)
    if first_function == "assemble_context":
        return _page_steps() if page else [_step(name) for name in _BUILD]
    return None


def branched(steps: Sequence[RunStep], stages: Sequence[str]) -> list[RunStep]:
    """Return the path with the stages the run takes, kept up to the classification."""
    head = [step.id for step in steps].index("classify") + 1
    return [*steps[:head], *_stage_steps(stages)]


def _with_status(step: RunStep, status: str) -> RunStep:
    """Return the step with another status."""
    return step.model_copy(update={"status": status})


def started(steps: Sequence[RunStep], name: str) -> list[RunStep]:
    """Return the list with `name` running and every step after it not started.

    A step it takes over from is finished. A step the run went back before is to be done
    again, so it is pending.
    """
    found = list(steps)
    if all(step.id != name for step in found):
        reached = [i for i, step in enumerate(found) if step.status != "pending"]
        found.insert(reached[-1] + 1 if reached else 0, _step(name))
    at = next(i for i, step in enumerate(found) if step.id == name)
    before = [_with_status(step, "done") if step.status in _ACTIVE else step
              for step in found[:at]]
    after = [_with_status(step, "pending") for step in found[at + 1:]]
    return [*before, _with_status(found[at], "running"), *after]


def ended(steps: Sequence[RunStep], name: str, status: StepStatus) -> list[RunStep]:
    """Return the list with `name` as it ended: done, or failed for a check not passed."""
    return [_with_status(step, status) if step.id == name else step for step in steps]


def settled(steps: Sequence[RunStep], status: RunStatus) -> list[RunStep]:
    """Return the list as it stands after the run got this status."""
    if status in (RunStatus.WAITING_HUMAN, RunStatus.WAITING_HOST):
        changes = {"running": status.value}
    elif status is RunStatus.RUNNING:
        changes = dict.fromkeys(("waiting_human", "waiting_host"), "running")
    elif status is RunStatus.COMPLETED:  # what was not reached never will be
        changes = {**dict.fromkeys(_ACTIVE, "done"), "pending": "skipped"}
    elif status is RunStatus.CANCELLED:
        changes = dict.fromkeys(_ACTIVE, "pending")
    else:
        changes = dict.fromkeys(_ACTIVE, "failed")
    return [_with_status(step, changes.get(step.status, step.status)) for step in steps]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: Going back sets the later steps to pending; a check not passed
#   is not done; plain labels. (#BO-4600f-1)
# - 2026-12-25 [python-coder]: Step lists of the planning and build routes. (#BO-4600f-1)
# - 2026-12-28 [python-coder]: The steps of the merge question. (#BO-4600i-1-vii)
# - 2026-12-30 [python-coder]: The steps of a page run. (#BO-3500e-3)
# ====================================================================
