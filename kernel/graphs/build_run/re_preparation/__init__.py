"""
MODULE: kernel.graphs.build_run.re_preparation
GOAL: Clear and prepare again, once, a wrong version the run prepared itself that no test noticed
    twice, and word the question that shows both alterations.
BUSINESS CONTEXT: DK-900b-1-xvi. The preparer may plant a wrong version no test can notice. At
    the second time, before the test writer is asked again, the run clears that one stored form
    through the existing reset command (TQ-500g-1-xvi, trigger build-run) and asks the preparer
    again. This is the one exception to "only the operator clears": never a declared or noticed
    wrong version, never one this run did not prepare, once per wrong version and run.
ARCHITECTURE: Called from the wrong-version check, so the build graph has no new node or edge and
    a stopped run stays resumable. The durable truth of the limit is the step records of this run
    (one per re-preparation, written before the reset); the checkpoint holds the same under
    "re_prepared" (folded name -> name, first, new) and under "unnoticed" the alteration of each
    name that went unnoticed, with the drafts of the tests it did so under: another alteration
    of the name starts the count again. Eligibility comes from data on the wrong version: the
    writer's manifest and the preparer's replies of this run, never a name.
"""

# criterion: DK-900b-1-xvi
from __future__ import annotations

from collections.abc import Mapping
import json
import logging
from pathlib import Path
from typing import Any

from kernel.graphs import runtime
from kernel.graphs.build_run import author_steps, scripts
from kernel.graphs.build_run.request import StageStop
from kernel.graphs.build_run.state import WRONG_CHECK, BuildState, RunEnv
from kernel.graphs.workspace_steps.tree import read_bytes

logger = logging.getLogger(__name__)

TRIGGER = "build-run"
_RESET = "wrong_version_reset"


def _key(name: str) -> str:
    """The name as the pin store folds it: trimmed and case-folded."""
    return name.strip().casefold()


def _survivors(answer: Mapping[str, Any] | None) -> set[str]:
    """The folded names the gate's or the question's answer calls unnoticed."""
    verdict = (answer or {}).get("verdict") or answer or {}
    return {_key(item["wrong_version"]) for item in verdict.get("survivors") or []}


def _records(env: RunEnv) -> dict[str, dict[str, Any]]:
    """What this run has cleared so far, by folded name, from its step records."""
    found: dict[str, dict[str, Any]] = {}
    for step in env.store.read_step_runs(env.run_id):
        if step.node_id == author_steps.RE_PREPARATION:
            found.update(step.output or {})
    return found


def _planted(replacements: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """An alteration as the writer stores it: path, old and new of each replacement."""
    return [{part: item.get(part) for part in ("path", "old", "new")}
            for item in replacements or []]


def _drafts(unnoticed: Mapping[str, Any], entry: Mapping[str, Any]) -> set[int]:
    """The test drafts under which this very alteration already went unnoticed."""
    seen = unnoticed.get(_key(entry["name"])) or {}
    same = seen.get("replacements") == _planted(entry.get("replacements"))
    return set(seen["drafts"]) if same else set()


def _replies(env: RunEnv) -> list[tuple[str, list[dict[str, Any]]]]:
    """Each (folded name, alteration) a preparer reply of this run gave."""
    return [(_key(entry["name"]), _planted(entry.get("replacements")))
            for step in env.store.read_step_runs(env.run_id)
            if step.node_id == "prepare_wrong_versions" and step.node_kind == "model"
            for entry in ((step.output or {}).get("payload") or {}).get("entries") or []]


def _manifest(answer: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The entries of the manifest the writer made for the runs of this answer.

    Raises:
        StageStop: If the manifest cannot be read.
    """
    path = (answer.get("writer") or {}).get("manifest_path")
    data = read_bytes(Path(path)) if path else None
    try:
        return list(json.loads(data or b"")["entries"])
    except (ValueError, KeyError, TypeError) as exc:
        logger.warning("the manifest %s of the wrong versions cannot be read: %s", path, exc)
        raise StageStop(WRONG_CHECK, kind="step_answer", code="wrong_version_re_preparation_failed",
                        remedy=f"the manifest {path} cannot be read: {exc}") from exc


def _reason(
    entry: Mapping[str, Any], *, survivors: set[str],
    replies: list[tuple[str, list[dict[str, Any]]]],
    drafts: set[int], cleared: Mapping[str, Any], goes_back: bool,
) -> str | None:
    """Why this wrong version is not prepared again; None when it is."""
    key = _key(entry["name"])
    if key not in survivors:
        return "the tests noticed it"
    if entry.get("source") == "declared" or (key, _planted(entry.get("replacements"))) not in replies:
        return "its replacement was not prepared by this run"
    if len(drafts) < 2:
        return "it went unnoticed fewer than two times"
    if key in cleared:
        return "it was already prepared again in this run"
    if not goes_back:
        return "the tests are not drafted again"
    return None


def interrupted(env: RunEnv, number: int) -> dict[str, Any] | None:
    """The names an earlier drive of this very check cleared or was about to clear."""
    done = runtime.completed_step(env.store, env.run_id, author_steps.RE_PREPARATION, number)
    return dict(done.output or {}) if done else None


def due(
    env: RunEnv, state: BuildState, number: int, answer: Mapping[str, Any], goes_back: bool,
) -> dict[str, Any] | None:
    """The wrong versions of this check to prepare again, recorded before anything is cleared.

    Args:
        env: The drive.
        state: The run's state before this check.
        number: Which check this is.
        answer: The wrong-version gate's answer.
        goes_back: Whether the run would give the tests back to the test writer.

    Returns:
        By folded name the name and the alteration planted first, or None.
    """
    survivors = _survivors(answer)
    if not survivors:
        return None
    replies, cleared = _replies(env), _records(env)
    unnoticed = state.get("unnoticed") or {}
    plan: dict[str, Any] = {}
    for entry in _manifest(answer):
        key = _key(entry["name"])
        why = _reason(entry, survivors=survivors, replies=replies, cleared=cleared,
                      drafts=_drafts(unnoticed, entry) | {state["test_attempt"]},
                      goes_back=goes_back)
        if why is None:
            plan[key] = {"name": entry["name"], "first": entry["replacements"]}
            logger.warning("wrong version %r went unnoticed twice and is prepared again",
                           entry["name"])
        else:
            logger.info("wrong version %r is not prepared again: %s", entry["name"], why)
    if not plan:
        return None
    runtime.record_step(env.store, env.run_id, author_steps.RE_PREPARATION, "code",
                        attempt=number, output=plan)
    return plan


def _reset(env: RunEnv, state: BuildState, number: int, plan: Mapping[str, Any]) -> None:
    """Clear the stored form of each planned name once, with the existing reset command.

    Raises:
        StageStop: If the command could not clear; nothing counts as noticed then.
    """
    if runtime.completed_step(env.store, env.run_id, _RESET, number) is not None:
        return
    root = Path(state["workspace"])
    answers = []
    for item in plan.values():
        done = scripts.call(env, WRONG_CHECK, scripts.WV_WRITER, [
            "reset", "--work-key", state["ac_id"], "--name", item["name"],
            "--trigger", TRIGGER, "--test-root", str(root)], cwd=root)
        answer = scripts.answer_of(WRONG_CHECK, scripts.WV_WRITER, done)
        if done.exit_code != 0 or answer.get("error") is not None:
            logger.warning("the reset of wrong version %r failed: %s", item["name"],
                           answer.get("error"))
            raise StageStop(WRONG_CHECK, kind="step_answer", code="wrong_version_reset_failed",
                            step_answer=done.stdout, remedy=(
                                f"the stored wrong version '{item['name']}' could not be "
                                f"cleared: {answer.get('error') or scripts.said(done)}"))
        answers.append(answer)
    runtime.record_step(env.store, env.run_id, _RESET, "code", attempt=number,
                        output={"cleared": answers})


def prepare_again(
    env: RunEnv, state: BuildState, number: int, plan: Mapping[str, Any],
    reply: Mapping[str, Any] | None,
) -> tuple[int, dict[str, Any]]:
    """Clear the planned names, ask the preparer again and merge its reply.

    It is asked for the planned names and for any other that has no stored form at this moment.

    Returns:
        The preparer attempt and the reply to check: the new entries in place of the earlier
        ones, every other earlier entry kept.

    Raises:
        StageStop: If the reset or the preparer's step failed.
    """
    _reset(env, state, number, plan)
    attempt = author_steps.preparer_attempt(env, state)
    new = author_steps.prepare(
        env, state, attempt, before={key: item["first"] for key, item in plan.items()})
    if new is None:
        logger.warning("the cleared wrong versions %s are not owed to be prepared again",
                       ", ".join(plan))
        raise StageStop(WRONG_CHECK, kind="step_answer",
                        code="wrong_version_re_preparation_failed",
                        remedy=f"nothing is owed for the cleared {', '.join(plan)}")
    asked = {*plan, *(_key(entry["name"]) for entry in new.get("entries", []))}
    kept = [entry for entry in (reply or {}).get("entries") or []
            if _key(entry["name"]) not in asked]
    return attempt, {**new, "entries": [*kept, *new.get("entries", [])]}


def failed(plan: Mapping[str, Any], said: str) -> StageStop:
    """The named stop of a second preparation that gave nothing to check."""
    names = ", ".join(item["name"] for item in plan.values())
    logger.warning("wrong version %s could not be prepared again: %s", names, said[-900:])
    return StageStop(WRONG_CHECK, kind="output_rejected",
                     code="wrong_version_re_preparation_failed", step_answer=said,
                     remedy=f"'{names}' was cleared and could not be prepared again: "
                            f"{said.strip()[-900:]}")


def settled(
    env: RunEnv, state: BuildState, plan: Mapping[str, Any] | None,
    answer: Mapping[str, Any],
) -> dict[str, Any]:
    """The state after a check: which alteration of each name went unnoticed under which test
    drafts, and what was prepared again.
    """
    unnoticed = dict(state.get("unnoticed") or {})
    survivors = _survivors(answer)
    for entry in _manifest(answer) if survivors else []:
        if (key := _key(entry["name"])) in survivors:
            unnoticed[key] = {
                "replacements": _planted(entry.get("replacements")),
                "drafts": sorted(_drafts(unnoticed, entry) | {state["test_attempt"]})}
    done = {**{key: {**item, "new": []} for key, item in _records(env).items()},
            **(state.get("re_prepared") or {})}
    if plan:
        new = {_key(entry["name"]): entry["replacements"] for entry in _manifest(answer)}
        done.update({key: {**item, "new": new.get(key, [])} for key, item in plan.items()})
    return {"unnoticed": unnoticed, "re_prepared": done}


def _shown(replacements: list[dict[str, Any]]) -> str:
    """One alteration as text a reader can compare."""
    return "\n".join(f"  path: {r['path']}\n  old: {r['old']}\n  new: {r['new']}"
                     for r in replacements)


def twice_text(done: Mapping[str, Any] | None, answer: Mapping[str, Any] | None) -> str:
    """The part of the question about the unnoticed versions that were prepared twice."""
    names = _survivors(answer)
    return "".join(
        f"The wrong version '{item['name']}' was prepared twice and no test noticed it.\n"
        f"First alteration:\n{_shown(item['first'])}\n"
        f"New alteration:\n{_shown(item['new'])}\n"
        for key, item in (done or {}).items() if key in names)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-01 [python-coder]: New module. (#DK-900b-1-xvi)
# - 2027-01-01 [python-coder]: The first version only held functions no step called; the
#   check now clears, asks again and checks. (#DK-900b-1-xvi)
# - 2027-01-01 [python-coder]: Drafts were counted per name, so another alteration was cleared
#   after one miss; a further key in the reply switched it off; another name without a stored
#   form was left out of the second preparation. (#DK-900b-1-xvi)
# ====================================================================
