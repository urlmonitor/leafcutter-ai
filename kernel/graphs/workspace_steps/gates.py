"""
MODULE: kernel.graphs.workspace_steps.gates
GOAL: One of the fast lane's gates on the workspace, the commit's lint check, the pull request's
    type check, and the question after a gate refused again.
BUSINESS CONTEXT: DK-900b-1-ii / DK-900b-1-ix / DK-900b-1-xx / DK-1300a-1. The red and the green gate are asked
    and questioned the same way, in the test block and in the build run.
ARCHITECTURE: The gates are the fast lane's own commands and their answers are handed on unchanged.
    ask() only writes the question; waiting for the answer is a node of its own, because that node
    runs again when the run is continued.
"""

# criterion: DK-900b-1-ix
# criterion: DK-900b-1-xx
# criterion: DK-1300a-1
from __future__ import annotations

from collections.abc import Mapping
import json
import logging
from pathlib import Path
from typing import Any

from kernel.contracts import Choice, HumanQuestion
from kernel.contracts.base import sha256_hex
from kernel.contracts.enums import RunStatus
from kernel.graphs import runtime
from kernel.graphs.workspace_steps import scripts
from kernel.graphs.workspace_steps.env import AC_ROOT, CHOICES, RunEnv, StageStop
from kernel.persistence.base import NodeFailure

logger = logging.getLogger(__name__)

_LINT_OUTCOMES = ("ok", "nothing_to_inspect", "refused")


def gate_id(stage: str) -> str:
    """The id a decision names to answer the gate of a stage."""
    return f"gate_{stage}"


def gate(env: RunEnv, state: Mapping[str, Any], node: str, command: str) -> dict[str, Any]:
    """Run one of the fast lane's gates on the workspace and return its answer."""
    root = Path(state["workspace"])
    done = scripts.call(env, node, scripts.FAST_LANE, [
        command, "--ac-ids", state["ac_id"], "--test-root", str(root),
        "--ac-root", str(root / AC_ROOT)], cwd=root)
    return scripts.answer_of(node, scripts.FAST_LANE, done)


def lint(env: RunEnv, state: Mapping[str, Any], node: str, files: list[str]) -> list[str]:
    """The findings of the commit's lint check on the Python files among these files.

    Raises:
        StageStop: If the lint check gives no verdict.
    """
    names = [name for name in files if name.endswith(".py")]
    if not names:
        return []
    done = scripts.call(env, node, scripts.LINT, ["--mode", "files", "--json", "--files", *names],
                        cwd=Path(state["workspace"]))
    answer = scripts.answer_of(node, scripts.LINT, done)
    if answer.get("outcome") not in _LINT_OUTCOMES:
        raise StageStop(
            node, kind="step_answer", code="lint_not_checked", step_answer=done.stdout,
            remedy=f"the lint check gave no verdict: {answer.get('detail')}")
    return [f"{item['path']}:{item['line']}:{item['col']}: {item['code']} {item['message']}"
            for item in answer.get("findings") or []]


def types(
    env: RunEnv, state: Mapping[str, Any], node: str, files: list[str],
) -> dict[str, Any]:
    """What the pull request's type check says about the Python files among these files.

    Returns:
        dict: {"types": findings} when it refuses, {"types_not_checked": reason} when the project
            or this Python has no such check, else {}.

    Raises:
        StageStop: If a check that is there gives no verdict.
    """
    names = [name for name in files if name.endswith(".py")]
    if not names:
        return {}
    root = Path(state["workspace"])
    done = scripts.call(env, node, scripts.TYPES, ["--root", str(root), "--files", *names],
                        cwd=root, seconds=scripts.TYPES_SECONDS)
    answer = scripts.answer_of(node, scripts.TYPES, done)
    outcome, detail = answer.get("outcome"), str(answer.get("detail"))
    findings = list(answer.get("findings") or [])
    if outcome == "not_available":
        logger.warning("run %s: types are not checked: %s", env.run_id, detail)
        return {"types_not_checked": detail}
    if outcome in ("ok", "nothing_to_inspect") and not findings:
        return {}
    if outcome == "refused" and findings:
        return {"types": findings}
    raise StageStop(node, kind="step_answer", code="types_not_checked", step_answer=done.stdout,
                    remedy=f"the type check gave no verdict: {detail}")


def with_lint(answer: Mapping[str, Any], findings: list[str]) -> dict[str, Any]:
    """The gate's answer, with the findings under \"lint\" when there are any."""
    return {**answer, "lint": findings} if findings else dict(answer)


def lint_reason(answer: Mapping[str, Any]) -> str | None:
    """The sentence naming the first lint finding of a gate's answer; None without one."""
    findings = answer.get("lint")
    return f"the lint check of the commit refuses {findings[0]}" if findings else None


def types_reason(answer: Mapping[str, Any]) -> str | None:
    """The sentence naming the first type finding of a gate's answer; None without one."""
    findings = answer.get("types")
    return f"the type check of the pull request refuses {findings[0]}" if findings else None


def ask(
    env: RunEnv, state: Mapping[str, Any], *, stage: str, node: str, number: int, code: str,
    question: str, consequences: Mapping[str, str], answer: Mapping[str, Any],
) -> dict[str, Any]:
    """Record the failure and write the question the run is about to wait at."""
    asked = gate_id(stage)
    key = sha256_hex(f"{env.run_id}:{asked}:{number}")[:16]
    packet = HumanQuestion(
        id=f"int-{key}", work_item_id=f"work-{key}", question=question, state_revision=0,
        choices=[Choice(id=name, label=name, consequences=consequences[name])
                 for name in CHOICES], free_text_allowed=False)
    env.store.save_interaction(env.run_id, packet)
    failure = NodeFailure(
        node=node, kind="output_rejected", code=code, attempt=number, handling="M2",
        restartable=False, step_answer=json.dumps(answer),
        input_fingerprint=f"sha256:{sha256_hex(f'{env.run_id}:{stage}:{number}')}",
        remedy=(f"the {node} failed: {code}; answer the gate {asked}. The requirement "
                "stays claimed until the run is finished or cancelled."))
    runtime.set_run_status(env.store, env.run_id, RunStatus.WAITING_HUMAN,
                           f"the {node} failed", failure=failure)
    runtime.record_step(env.store, env.run_id, f"open_{asked}", "gate", attempt=number)
    return {"interaction_id": packet.id, "decision": None}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-02 [python-coder]: Moved out of build_run.gate_steps. (#DK-1300a-1)
# - 2027-01-02 [python-coder]: The type check of the pull request. (#DK-900b-1-xx)
# ====================================================================
