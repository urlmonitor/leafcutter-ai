"""
MODULE: kernel.graphs.build_run.answer
GOAL: How an answered build run goes on: the route's check before an answer is recorded, and
    the continuation of the graph with the recorded answer.
BUSINESS CONTEXT: DK-900b-1-ii / DK-900f-1 / DK-900f-5. A person answers a gate and the same
    run goes on by itself; an answer the run could not take is refused before it takes the
    answer slot.
ARCHITECTURE: The answer entry of the `build-feature` route (kernel.graphs.answering
    .continuation). check() changes nothing. resume() and apply() never write the ledger. The
    record says "waiting" before the asking process has let go of the run, so check() takes the
    run's lock first. A process that died while asking leaves the checkpoint before the asking
    node; ask_again() runs that node, which asks the same question under the same id.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
import sqlite3
from typing import Any

from langgraph.types import Command

from kernel.contracts.enums import RunStatus
from kernel.graphs import runtime
from kernel.graphs.answering.continuation import RunHeld, driving
from kernel.graphs.build_run.drive import drive, outcome, run_env, snapshot
from kernel.graphs.build_run.gate_steps import ASKING_NODES, pending_stage
from kernel.graphs.build_run.request import BuildOutcome, DecisionRefused, StageStop
from kernel.graphs.build_run.state import (
    MERGE_CHOICES,
    MERGE_STAGE,
    RED_CHOICES,
    RunEnv,
)
from kernel.graphs.workspace_steps.tree import Ledger
from kernel.persistence.recorded_cancel import RunIsCancelled

logger = logging.getLogger(__name__)


def is_asking(waiting: tuple[str, ...]) -> bool:
    """Whether the checkpoint stopped before a gate's question was asked to its end."""
    return bool(waiting) and waiting[0] in ASKING_NODES


def ask_again(env: RunEnv) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Return the state of a run this process holds, after finishing a half-asked question."""
    values, waiting = snapshot(env)
    if is_asking(waiting):
        drive(env, None)
        values, waiting = snapshot(env)
    return values, waiting


class _StillDriven(DecisionRefused):
    """The asking process, or another one, did not let go of the run in time."""


def _stash(paths: list[str]) -> str:
    """The command that sets exactly these files aside."""
    named = " ".join(f'"{path}"' if " " in path else path for path in paths)
    return f"`git stash push -u -- {named}`"


def _way_back(ledger: Ledger, stop: StageStop) -> str:
    """Say what to do about a workspace that cannot take an answer, losing no work.

    The step's own refusal tells a person to commit; after an answer is asked for, a commit on
    this branch would get every answer refused, so this path has its own words.
    """
    if stop.code == "foreign_changes":
        paths = ledger.foreign()
        return (f"the workspace holds changes this run did not make: {', '.join(paths)}. Set "
                f"them aside with {_stash(paths)}, do not commit them on this branch, then "
                "answer again.")
    if stop.code == "head_moved":
        paths = ledger.theirs()
        aside = f"{_stash(paths)} sets your own files aside (not the run's); then " if paths else ""
        return (f"{stop.remedy}. To go back without losing your work: `git branch <new-name>` "
                f"keeps your commits, `git reset --mixed {ledger.head()}` moves the branch back "
                f"and leaves every file as it is; {aside}answer again.")
    if stop.code == "run_files_changed":
        return (f"these files of the run were changed after it wrote them: "
                f"{', '.join(ledger.rewritten())}. Keep your copy. `retry` and `redraft` need "
                "the run's version, which is stored nowhere you can reach: restore it only if "
                "your editor still has it. Otherwise answer `cancel`, which ends the run and "
                "keeps your version. If you stashed your change, run `git stash pop` first.")
    if stop.code in ("branch_changed", "detached_head", "on_default_branch"):
        return f"{stop.remedy}. `git switch {ledger.branch()}`, then answer again."
    return f"{stop.remedy}. Then answer again."


def _require_workspace(env: RunEnv, values: Mapping[str, Any], node: str, action: str) -> None:
    """Refuse an answer the workspace cannot take now.

    A cancel only takes the run's own files back, so foreign changes do not stop it; another
    branch or HEAD does, because nothing can be taken back there.

    Raises:
        DecisionRefused: Naming the branch or the files.
    """
    ledger = Ledger(env.run_dir, Path(values["workspace"]))
    try:
        if action == "cancel":
            ledger.on_branch(node)
        else:
            ledger.verify(node)
    except StageStop as stop:
        logger.warning("run %s: the workspace cannot take %s: %s", env.run_id, action, stop)
        message = f"Nothing was recorded: {_way_back(ledger, stop)}"
        raise DecisionRefused(message) from stop


def _require_offered(
    env: RunEnv, values: Mapping[str, Any], waiting: tuple[str, ...], action: str,
) -> None:
    """Refuse an answer the pending question cannot take.

    The merge question does not touch the workspace, so only a gate looks at it.

    Raises:
        DecisionRefused: If the run waits at nothing, at another question, or cannot do it.
    """
    stage = pending_stage(values, waiting)
    if not (stage or is_asking(waiting)):
        message = f"run {env.run_id} does not wait at a build gate"
        raise DecisionRefused(message)
    merging = stage == MERGE_STAGE or waiting[0] == "open_merge"
    offered = MERGE_CHOICES if merging else RED_CHOICES
    if action not in offered:
        message = f"the run asks for one of {', '.join(offered)}"
        raise DecisionRefused(message)
    if action == "request_changes":
        message = "Nothing was recorded: this install cannot work feedback in yet."
        raise DecisionRefused(message)
    if not merging:
        _require_workspace(env, values, waiting[0], action)


def check(run_id: str, response: Mapping[str, Any], *, install_root: Path) -> None:
    """Refuse an answer the run could not be continued with; change nothing.

    Args:
        run_id: The waiting run.
        response: The answer object: choice_id.
        install_root: The deployed .leafcutter install root.

    Raises:
        DecisionRefused: A ValueError; no gate offers the choice, the run does not wait at a
            gate, it is still being driven, or the workspace cannot take the answer.
    """
    action = response.get("choice_id")
    if action not in (*RED_CHOICES, *MERGE_CHOICES):
        message = f"a build gate offers {', '.join(RED_CHOICES)}"
        raise DecisionRefused(message)
    env = run_env(install_root, run_id)
    try:
        with driving(env, _StillDriven):
            values, waiting = snapshot(env)
            _require_offered(env, values, waiting, str(action))
    except _StillDriven as exc:
        logger.warning("run %s: the answer is refused: %s", run_id, exc)
        message = f"Nothing was recorded: {exc}. Try again in a moment."
        raise DecisionRefused(message) from exc
    except sqlite3.Error as exc:
        logger.warning("run %s: its checkpoint cannot be read: %s", run_id, exc)
        message = f"Nothing was recorded: the checkpoint of run {run_id} cannot be read: {exc}"
        raise DecisionRefused(message) from exc


def apply(env: RunEnv, response: Mapping[str, Any]) -> BuildOutcome:
    """Continue the graph of a run this process holds with the answer recorded for its gate.

    A run with a recorded cancel is left as it is.

    Raises:
        RunIsCancelled: If the cancel is recorded after that look, at the write of running.
    """
    record = env.store.get_run(env.run_id)
    if record.cancel is not None:
        logger.warning("run %s was cancelled; its answer is not carried out", env.run_id)
        return outcome(env)
    if record.status is not RunStatus.RUNNING:
        runtime.set_run_status(env.store, env.run_id, RunStatus.RUNNING,
                               "the recorded answer is carried out")
    asked = snapshot(env)[0].get("interaction_id")
    return drive(env, Command(
        resume={"action": response["choice_id"], "interaction_id": asked}))


def resume(run_id: str, answer: Mapping[str, Any], *, install_root: Path) -> None:
    """Continue an answered run that is already `running`; a cancelled run is left as it is.

    Args:
        run_id: The answered run.
        answer: The recorded submission.
        install_root: The deployed .leafcutter install root.

    Raises:
        RunHeld: Another process drives the run.
        DecisionRefused: Its checkpoint does not wait at the answered question.
    """
    env = run_env(install_root, run_id)
    with driving(env, RunHeld):
        values, waiting = ask_again(env)
        if env.store.is_cancelled(run_id):
            logger.warning("run %s was cancelled; its answer is not carried out", run_id)
            return
        stage = pending_stage(values, waiting)
        if stage is None or answer["interaction_id"] != values["interaction_id"]:
            message = (f"run {run_id} does not wait at the answered question "
                       f"{answer['interaction_id']}")
            raise DecisionRefused(message)
        try:
            apply(env, answer["response"])
        except RunIsCancelled as exc:  # cancelled after the check above
            logger.warning("run %s: its answer is not carried out: %s", run_id, exc)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Answer entry of the build route. (#DK-900b-1-ii) (#DK-900f-1)
#   (#DK-900f-5)
# - 2026-12-25 [python-coder]: A refused workspace gets a way back that loses no work; a
#   cancel recorded meanwhile is not overwritten. (#DK-900f-5)
# - 2026-12-26 [python-coder]: A changed file of the run had no way out in its refusal; the
#   stash command names the person's files only. (#DK-900f-5)
# - 2026-12-27 [python-coder]: A cancel recorded while an answer is carried out ends the worker
#   as cancelled, not as a crash. (#DK-900f-2-iii)
# - 2026-12-28 [python-coder]: The answers of the merge question. (#BO-4600i-1-vii)
# - 2027-01-02 [python-coder]: The graph is told which question the answer is for. (#DK-1300a-1)
# ====================================================================
