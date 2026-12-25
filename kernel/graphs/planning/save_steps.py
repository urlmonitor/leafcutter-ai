"""
MODULE: kernel.graphs.planning.save_steps
GOAL: The stage save: write exactly the bytes the gate showed and commit exactly those paths
    through the shared commit step; before the last save, approve the run's records.
BUSINESS CONTEXT: DK-900d-1. Nothing a draft folder holds at save time is committed, and no run
    commits on main.
ARCHITECTURE: approve_acs.py and commit_changes.py are run as processes with argument lists.
    Before writing, the branch must be the run's, no store file outside the approved list may be
    changed (the commit step would take an edited parent along) and no approved file may have
    moved since the gate. The approval step and the generator run in a copy (checks.derived);
    only their texts are written, only what the generator changed is added, and everything is checked again right before the commit. Line endings do
    not count as a change. The commit message follows the plan-feature workflow, so its stage and ids can
    be read from git.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

from kernel.graphs import runtime
from kernel.graphs.planning import routing, workspace
from kernel.graphs.planning.checks import derived
from kernel.graphs.planning.request import DecisionRefused, PlanningRefused, StageStop
from kernel.graphs.planning.state import PlanningState, RunEnv

logger = logging.getLogger(__name__)

_APPROVE = "scripts/ac_store/approve_acs.py"
_COMMIT = "scripts/commit_changes.py"
_SAVED = ("committed", "nothing_to_commit")


def _apply(state: PlanningState) -> None:
    """Write the approved bytes into the workspace."""
    root = Path(state["workspace"])
    for path, text in state["files"].items():
        workspace.write_text(root / path, text)


def unchanged(
    env: RunEnv, state: PlanningState, node: str, *, written: bool = False,
) -> None:
    """Require the branch of the run's start and a store that holds only approved changes.

    Args:
        env: The drive.
        state: The run's state.
        node: The step asking.
        written: Require every approved file to hold the approved text, not its earlier one.

    Raises:
        StageStop: If the branch, a store file outside the approved list or an approved or
            generated file is not as it has to be.
    """
    root = Path(state["workspace"])
    try:
        branch = workspace.authoring_branch(root)
    except PlanningRefused as exc:
        raise StageStop(node, kind="workspace", code="protected_branch", remedy=str(exc)) from exc
    if branch != state["branch"]:
        raise StageStop(node, kind="workspace", code="branch_changed", remedy=(
            f"the workspace is on {branch}; the run was started on {state['branch']}"))
    files = state.get("files") or {}
    if not files:  # the covered gate is about no file
        return
    noted = _noted(env.run_dir / f"derived-{state['stages'][state['stage_index']]}.json")
    changes = workspace.store_changes(root)
    others = sorted(set(changes) - set(files) - set(noted))
    if others:
        raise StageStop(node, kind="workspace", code="unapproved_store_changes", remedy=(
            "the stores hold changes the gate did not list; commit, stash or remove them: "
            f"{', '.join(others)}"))
    for path, text in files.items():
        current = workspace.read_text(root / path)
        found = workspace.fingerprint(current)
        if found == workspace.fingerprint(text) or (not written and found == state["base"][path]):
            continue
        raise _differs(node, path, new=state["base"][path] is None)
    for path, text in noted.items():
        if path in changes and workspace.fingerprint(
                workspace.read_text(root / path)) != workspace.fingerprint(text):
            raise _differs(node, path, new=changes[path] == "??")


def require_unchanged(env: RunEnv, values: Mapping[str, Any], gate: str) -> None:
    """Refuse an approval the workspace cannot take, while the decision is still open.

    Raises:
        DecisionRefused: Naming the run's branch or the changed file.
    """
    try:
        unchanged(env, cast("PlanningState", values), gate)
    except StageStop as stop:
        logger.warning("run %s: %s", env.run_id, stop)
        raise DecisionRefused(stop.remedy) from stop


def _differs(node: str, path: str, *, new: bool) -> StageStop:
    """A file is not what was approved: say how the run goes on."""
    back = "delete it" if new else f"put it back with 'git checkout -- {path}'"
    then = ("answer the gate again" if node.startswith("gate_")
            else "continue the run (continue_planning_run)")
    return StageStop(node, kind="workspace", code="changed_since_approval", remedy=(
        f"{path} differs from what the gate showed (a commit hook may have rewritten it); "
        f"nothing of this stage was committed. To go on, {back}, then {then}. A hook that "
        "would rewrite it again has to be changed first."))


def _noted(path: Path) -> dict[str, str | None]:
    """Return the generated files an earlier attempt of this save noted."""
    text = workspace.read_text(path)
    return json.loads(text) if text else {}


def approve(env: RunEnv, state: PlanningState, stage: str) -> dict[str, Any]:
    """Code step: the store's approval step on every record of the run, in a copy.

    Nothing is written to the workspace here; the save writes the returned texts.
    """
    unchanged(env, state, "approve_acs")
    answer, files = derived.approved(env, state, env.install_root / _APPROVE)
    report = answer.answer if isinstance(answer.answer, dict) else None
    if answer.exit_code != 0 or report is None or report.get("failed"):
        raise StageStop(
            "approve_acs", kind="step_answer", code="approval_failed",
            remedy=f"the approval step failed: {answer.stderr.strip()[-600:]}",
            step_answer=answer.stdout)
    runtime.record_step(env.store, env.run_id, "approve_acs", "code")
    return {"files": files, "held": list(report.get("held") or [])}


def _generate(env: RunEnv, state: PlanningState, stage: str) -> list[str]:
    """Write what the generator derives from the approved files; return those paths."""
    root = Path(state["workspace"])
    made = derived.generated(env, state, f"save_{stage}")
    unchanged(env, state, f"save_{stage}", written=True)  # the generator ran a while
    note = env.run_dir / f"derived-{stage}.json"
    made = {**_noted(note), **made}
    workspace.write_text(note, json.dumps(made))  # before the files, so a retry knows them
    for path, text in made.items():
        workspace.write_text(root / path, text)
    return sorted(made)


def _message(state: PlanningState, env: RunEnv, stage: str) -> str:
    """The commit message of a stage, in the plan-feature workflow's form."""
    final = state["stage_index"] == len(state["stages"]) - 1
    return (f"plan-feature({routing.STAGES[stage].label}): {state['component']}\n\n"
            f"AC IDs: {', '.join(state.get('ac_ids', [])) or '(none)'}\n"
            f"run-id: {env.run_id}\n{'final commit of run' if final else 'mid-pipeline commit'}\n")


def _commit(env: RunEnv, state: PlanningState, stage: str, paths: list[str]) -> None:
    """Call the shared commit step once and require its saved answer."""
    node = f"save_{stage}"
    message = env.run_dir / node / "message.txt"
    workspace.write_text(message, _message(state, env, stage))
    answer = runtime.run_code_step(env.install_root / _COMMIT, [
        "--message-file", str(message), "--workspace", state["workspace"], "--supervised",
        "--run", env.run_id, *paths], cwd=Path(state["workspace"]))
    said = answer.answer if isinstance(answer.answer, dict) else {}
    status = said.get("status")
    if status not in _SAVED:
        hook = f", hook {said['hook_name']}" if said.get("hook_name") else ""
        raise StageStop(
            node, kind="step_answer", code=str(said.get("reason_code") or "no_answer"),
            remedy=(f"the stage save was not committed ({status or 'no answer'}{hook}): "
                    f"{said.get('reason') or answer.stderr.strip()[-600:]}"),
            step_answer=answer.stdout or answer.stderr)


def save(env: RunEnv, state: PlanningState, stage: str) -> dict[str, Any]:
    """Code step: save the approved stage on the authoring branch."""
    node = f"save_{stage}"
    if runtime.completed_step(env.store, env.run_id, node) is None:
        unchanged(env, state, node)
        _apply(state)
        paths = sorted(state["files"])
        if stage == routing.FINAL_STAGE:
            paths += _generate(env, state, stage)
        unchanged(env, state, node, written=True)  # right before the commit
        if paths:
            _commit(env, state, stage, paths)
        runtime.record_step(env.store, env.run_id, node, "code")
    return {"saved_artifacts": list(dict.fromkeys(
                [*state["saved_artifacts"], *sorted(state["files"])])),
            "stage_index": state["stage_index"] + 1}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Approval and stage save. (#DK-900d-1)
# - 2026-12-25 [python-coder]: The gate's workspace check, shared with the answer entry.
#   (#DK-900d-2)
# ====================================================================
