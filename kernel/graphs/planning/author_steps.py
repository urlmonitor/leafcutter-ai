"""
MODULE: kernel.graphs.planning.author_steps
GOAL: The authoring steps of a stage: the design pre-pass of the test design and the author's
    model step.
BUSINESS CONTEXT: DK-900d-1. An author proposes files into the run's draft folder; nothing
    reaches a store before the gate.
ARCHITECTURE: Each function takes (env, state, stage) and returns a state update. The pre-pass
    is the same script the test designer's admission runs again, with the same arguments.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from kernel.graphs import runtime
from kernel.graphs.planning import assignments, models, routing, workspace
from kernel.graphs.planning.request import StageStop
from kernel.graphs.planning.state import PlanningState, RunEnv

#: What every author's starting context is built from.
_AUTHOR_KEYS = ("request", "classification", "saved_artifacts")
_PRE_PASS = "scripts/ac_store/design_prepass.py"


def design_prepass(env: RunEnv, state: PlanningState, stage: str) -> dict[str, Any]:
    """Code step: the file facts the test designer is given."""
    root = Path(state["workspace"])
    ids = ",".join(sorted(assignments.handed_ids(state, stage)))
    answer = runtime.run_code_step(env.install_root / _PRE_PASS, [
        "--ids", ids, "--repo-root", str(root),
        "--store-root", str(root / workspace.AC_ROOT)], cwd=root)
    if answer.exit_code != 0 or not isinstance(answer.answer, dict):
        raise StageStop(
            "design_prepass", kind="step_answer", code="pre_pass_failed",
            remedy=f"the design pre-pass gave no report: {answer.stderr.strip()[-600:]}",
            step_answer=answer.stdout)
    path = env.drafts(state) / "pre-pass.json"
    workspace.write_text(path, json.dumps(answer.answer))
    runtime.record_step(env.store, env.run_id, "design_prepass", "code")
    return {"pre_pass": path.relative_to(root).as_posix()}


def author(env: RunEnv, state: PlanningState, stage: str) -> dict[str, Any]:
    """Model step: the stage's specialist proposes its files.

    A draft that failed its check is asked for again as a new attempt, with the findings.
    """
    node = f"author_{stage}"
    again = state.get("redraft") or {}
    if again.get("stage") != stage:
        again = {}
    attempt = again.get("attempt", 1)
    done = runtime.completed_step(env.store, env.run_id, node, attempt)
    fields = {} if done else assignments.inputs(env, state, stage)
    keys: tuple[str, ...] = _AUTHOR_KEYS
    context = state
    if again:
        keys = (*_AUTHOR_KEYS, "check_findings")
        context = {**state, "check_findings": again["findings"]}
    output = (done.output or {}) if done else models.run(
        env, context, node, routing.STAGES[stage].role, keys, fields, attempt)
    folder = Path(output["output_dir"])
    proposals = {name: workspace.read_text(folder / name)
                 for name in output["payload"]["files"]}
    return {"proposals": proposals, "draft_dir": str(folder)}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Pre-pass and author steps. (#DK-900d-1)
# ====================================================================
