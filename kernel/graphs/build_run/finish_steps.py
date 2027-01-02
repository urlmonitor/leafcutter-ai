"""
MODULE: kernel.graphs.build_run.finish_steps
GOAL: The code steps around the authors: claim the requirement, write the changelog entry,
    stage learned knowledge, run the wrong versions and mark the requirement done.
BUSINESS CONTEXT: DK-900b-1. Routine steps cost nothing and use the fast lane's scripts.
ARCHITECTURE: claim, emit_entry and mark_done (done_mark.rehearsal) run on a copy in the run's
    own folder; the run then writes the result through its ledger, so a killed process leaves no
    file it cannot recognise. The knowledge and wrong-version scripts need the workspace itself.
    DK-900b-1-xvi: the wrong-version check has re_preparation clear and prepare again a version
    that went unnoticed twice, and checks again, before it gives the tests back.
"""

# criterion: DK-900b-1-xvi

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from kernel.graphs import runtime
from kernel.graphs.build_run import (
    author_steps,
    gate_steps,
    preflight,
    re_preparation,
    scripts,
)
from kernel.graphs.build_run.done_mark import rehearsal
from kernel.graphs.build_run.request import StageStop
from kernel.graphs.build_run.state import AC_ROOT, WRONG_CHECK, BuildState, RunEnv
from kernel.graphs.workspace_steps.tree import Ledger, read_bytes, status, write_bytes


def _ledger(env: RunEnv, state: BuildState) -> Ledger:
    return Ledger(env.run_dir, Path(state["workspace"]))


def _scratch_store(env: RunEnv, state: BuildState, node: str) -> tuple[Path, Path]:
    """A store holding only a copy of the requirement as it was when the step first ran."""
    original = env.work(f"{node}.before.yaml")
    data = read_bytes(original)
    if data is None:
        data = read_bytes(Path(state["workspace"]) / state["record_path"]) or b""
        write_bytes(original, data)
    store = env.work(f"{node}-store")
    copy = store / Path(state["record_path"]).relative_to(AC_ROOT)
    write_bytes(copy, data)
    preflight.copy_children(Path(state["workspace"]) / AC_ROOT, data, store)
    return store, copy


def assemble_context(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Code step: claim the requirement; the run's context is the record the start read."""
    node = "assemble_context"
    ledger = _ledger(env, state)
    if runtime.completed_step(env.store, env.run_id, node) is None:
        ledger.verify(node)
        store, copy = _scratch_store(env, state, node)
        done = scripts.call(env, node, scripts.FAST_LANE, [
            "claim", "--ac-ids", state["ac_id"], "--ac-root", str(store)],
            cwd=Path(state["workspace"]))
        answer = scripts.answer_of(node, scripts.FAST_LANE, done)
        if done.exit_code != 0 or answer.get("claimed") != [state["ac_id"]]:
            raise StageStop(node, kind="step_answer", code="requirement_claimed",
                            remedy=f"the requirement could not be claimed: {scripts.said(done)}",
                            step_answer=done.stdout)
        ledger.write(node, state["record_path"], read_bytes(copy) or b"")
        runtime.record_step(env.store, env.run_id, node, "code", output=answer)
    return {}


def _payload(env: RunEnv, state: BuildState, node: str) -> str:
    """The changelog payload, built once so a repeated step writes the same entry."""
    saved = env.work("changelog-payload.json")
    data = read_bytes(saved)
    if data is not None:
        return data.decode("utf-8")
    root = Path(state["workspace"])
    done = scripts.call(env, node, scripts.FAST_LANE, [
        "changelog_payload", "--target-ac", state["ac_id"], "--built-ac-ids", state["ac_id"],
        "--files-modified", ",".join(state["changed_files"]), "--branch", state["branch"],
        "--ac-root", str(root / AC_ROOT)], cwd=root)
    text = json.dumps(scripts.answer_of(node, scripts.FAST_LANE, done))
    write_bytes(saved, text.encode("utf-8"))
    return text


def _emit(env: RunEnv, state: BuildState, node: str) -> str:
    """Write the entry into the run's folder, then into changelogs/ under a free name."""
    out = env.work("changelog")
    done = scripts.call(env, node, scripts.EMIT, ["--changelog-dir", str(out), "--payload", "-"],
                        cwd=Path(state["workspace"]), stdin=_payload(env, state, node))
    written = Path(done.stdout.strip())
    content = read_bytes(written) if done.exit_code == 0 and written.name else None
    if content is None:
        raise StageStop(node, kind="step_answer", code="changelog_failed",
                        remedy=f"the changelog entry was not written: {scripts.said(done)}")
    ledger = _ledger(env, state)
    name, number = written.name, 1
    while ledger.current(f"changelogs/{name}") is not None \
            and f"changelogs/{name}" not in ledger.owned():
        number += 1
        name = f"{written.stem}-{number}.md"
    ledger.write(node, f"changelogs/{name}", content)
    return f"changelogs/{name}"


def changelog_entry(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Code step: a changelog entry when the change owes one."""
    node = "changelog_entry"
    if runtime.completed_step(env.store, env.run_id, node) is not None:
        return {}
    _ledger(env, state).verify(node)
    root = Path(state["workspace"])
    done = scripts.call(env, node, scripts.FAST_LANE, [
        "changelog_requirement", "--files", ",".join(state["changed_files"])], cwd=root)
    answer = scripts.answer_of(node, scripts.FAST_LANE, done)
    if done.exit_code != 0 or not isinstance(answer.get("required"), bool):
        raise StageStop(node, kind="step_answer", code="changelog_failed",
                        remedy=f"the changelog rule gave no decision: {scripts.said(done)}")
    if answer["required"]:
        answer = {**answer, "entry": _emit(env, state, node)}
    runtime.record_step(env.store, env.run_id, node, "code", output=answer)
    return {}


def stage_knowledge(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Code step: let learned knowledge ride this change; a script that cannot run is no halt."""
    node = "stage_knowledge"
    if runtime.completed_step(env.store, env.run_id, node) is not None:
        return {}
    ledger = _ledger(env, state)
    ledger.on_branch(node)
    root = Path(state["workspace"])
    done = scripts.call(env, node, scripts.KNOWLEDGE, ["stage", "--working-dir", str(root)],
                        cwd=root)
    answer = done.answer if isinstance(done.answer, dict) else {
        "case": "did_not_run", "detail": scripts.said(done), "manifest": []}
    changed = status(root)
    ledger.adopt([name for name in answer.get("manifest") or [] if name in changed])
    ledger.verify(node)
    runtime.record_step(env.store, env.run_id, node, "code", output=answer)
    return {}


def _preparers_fault(answer: dict[str, Any]) -> bool:
    """Whether the failure comes from the preparer's reply, so asking again can help."""
    entries = (answer.get("writer") or {}).get("entries") or []
    return answer.get("stopped_at") == "write" or any(
        entry.get("status") == "could_not_prepare" for entry in entries)


def _reply(env: RunEnv, state: BuildState) -> tuple[int, Any]:
    """The preparer's reply to check, asked for again when the one at hand is not wanted."""
    attempt = author_steps.preparer_attempt(env, state)
    if attempt == state.get("wrong_version_attempt"):
        return attempt, state.get("wrong_version_reply")
    return attempt, author_steps.prepare(env, state, attempt)


def _checked(
    env: RunEnv, state: BuildState, attempt: int, reply: Any,
) -> tuple[str, dict[str, Any], bool, list[Any]]:
    """One run of the wrong-version gate: what it said, its answer, passed and the survivors."""
    node = WRONG_CHECK
    root = Path(state["workspace"])
    done = scripts.call(env, node, scripts.WV_GATE, [
        "finish", "--work-key", state["ac_id"], "--reply", "-", "--ac-ids", state["ac_id"],
        "--ac-root", str(root / AC_ROOT), "--test-root", str(root), "--base-ref", "HEAD"],
        cwd=root, stdin="" if reply is None else json.dumps(reply))
    answer = scripts.answer_of(node, scripts.WV_GATE, done)
    passed = answer.get("gate_passed") is True
    survivors = (answer.get("verdict") or {}).get("survivors") or []
    if not passed and _preparers_fault(answer):
        runtime.record_step(env.store, env.run_id, author_steps.REJECTED, "code",
                            outcome="failed", attempt=attempt, output=answer)
        survivors = []
    return done.stdout, answer, passed, survivors


def wrong_version_check(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Code step: the named tests must fail on each prepared wrong version."""
    node = WRONG_CHECK
    number = state.get("check_runs", 0) + 1
    if runtime.completed_step(env.store, env.run_id, node, number) is not None:
        return {"check_runs": number, **re_preparation.settled(env, state, None, {}),
                **gate_steps.gate_result(state, node, True, {})}
    root = Path(state["workspace"])
    recover = scripts.call(env, node, scripts.WV_RUNNER, ["recover", "--test-root", str(root)],
                           cwd=root)
    if recover.exit_code != 0:
        raise StageStop(node, kind="step_answer", code="wrong_version_recover_failed",
                        remedy=f"an interrupted wrong-version run was not undone: "
                               f"{scripts.said(recover)}")
    ledger = _ledger(env, state)
    ledger.verify(node)
    plan = re_preparation.interrupted(env, number)
    if plan is None:  # otherwise the first check already ran and its names are recorded
        attempt, reply = _reply(env, state)
        said, answer, passed, survivors = _checked(env, state, attempt, reply)
        if survivors:
            goes_back = gate_steps.gate_result(state, node, False, {})["gate_redraft"]
            plan = re_preparation.due(env, state, number, answer, goes_back)
    else:
        reply = state.get("wrong_version_reply")
    checked: dict[str, Any] = {}
    if plan:
        attempt, reply = re_preparation.prepare_again(env, state, number, plan, reply)
        said, answer, passed, survivors = _checked(env, state, attempt, reply)
        if not passed and not survivors:
            raise re_preparation.failed(plan, said)
        checked = {"wrong_version_reply": reply, "wrong_version_attempt": attempt}
    if not passed and not survivors:
        raise StageStop(node, kind="output_rejected", code="wrong_version_gate_failed",
                        step_answer=said, remedy=(
                            f"the wrong-version runs did not pass (stopped at "
                            f"{answer.get('stopped_at') or 'run'}): {said.strip()[-900:]}"))
    ledger.verify(node)
    runtime.record_step(env.store, env.run_id, node, "code", attempt=number,
                        outcome="completed" if passed else "failed", output=answer)
    return {"check_runs": number, **checked,
            **re_preparation.settled(env, state, plan, answer),
            **gate_steps.gate_result(state, node, passed, {"survivors": survivors})}


def mark_done(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Code step: the coverage-gated done mark, with the finished parents and derived files."""
    node = "mark_done"
    done = runtime.completed_step(env.store, env.run_id, node)
    if done is not None:
        return {"shortfalls": rehearsal.shortfalls(done.output or {})}
    ledger = _ledger(env, state)
    ledger.verify(node)
    answer, files = rehearsal.planned(
        env, node, state["ac_id"], Path(state["workspace"]), ledger)
    for path, content in files.items():
        ledger.write(node, path, content)
    runtime.record_step(env.store, env.run_id, node, "code", output=answer)
    return {"shortfalls": rehearsal.shortfalls(answer)}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 12:00 [python-coder]: Claim, changelog, knowledge, wrong versions and done mark.
#   (#DK-900b-1)
# - 2026-12-25 14:00 [python-coder]: An unusable preparer reply is not checked twice.
#   (#DK-900b-1)
# - 2026-12-25 18:00 [python-coder]: A composite ended completed while still todo, any stop
#   bought a second preparer reply, and a surviving wrong version had no way out. (#DK-900b-1)
# - 2026-12-26 09:00 [python-coder]: A refused done mark could be continued for ever and kept
#   the claim. (#DK-900b-1)
# - 2026-12-28 [python-coder]: The done mark runs in a repository of the run's own, so parents
#   close and derived product truth follows. (#ACD-600c-3)
# - 2027-01-01 [python-coder]: A run-prepared wrong version unnoticed twice is cleared and
#   prepared again before the tests go back. (#DK-900b-1-xvi)
# ====================================================================
