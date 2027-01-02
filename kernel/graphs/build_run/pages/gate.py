"""
MODULE: kernel.graphs.build_run.pages.gate
GOAL: The green gate of a page run and its question after a second failure.
BUSINESS CONTEXT: BO-3500e-3. The page check stands where the tests are; it is never skipped: an
    answer that is no clear pass or fail stops the run.
ARCHITECTURE: The nodes keep the names green_gate and open_code_gate, so model settings, gate ids
    and the edges are those of a code run; graph.py picks these functions for a page run.
    The script writes the index into the run's folder and the ledger writes it into the workspace,
    so a run that dies in between still knows its own file.
"""

# criterion: BO-3500e-3
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from kernel.graphs import runtime
from kernel.graphs.build_run import gate_steps, scripts
from kernel.graphs.build_run.request import StageStop
from kernel.graphs.build_run.state import GREEN_GATE, BuildState, RunEnv
from kernel.graphs.workspace_steps.tree import Ledger, read_bytes, status

INDEX = "docs/INDEX.md"
_CONSEQUENCES = {
    "retry": "The page check runs again on the same page; no model is called.",
    "redraft": "The author writes the page again with the check's reasons.",
    "cancel": "The run ends, its own files are removed and the claim is released.",
}


def page_answer(
    env: RunEnv, node: str, workspace: Path, page: str, *options: str,
) -> dict[str, Any]:
    """Run the page check and return its answer: passed, and the reasons when it did not.

    Raises:
        StageStop: If the script could not check the page or its answer contradicts itself.
    """
    done = scripts.call(env, node, scripts.PAGE_CHECK, [
        "--page", page, "--root", str(workspace), "--base", "HEAD", *options], cwd=workspace)
    answer = scripts.answer_of(node, scripts.PAGE_CHECK, done)
    if (done.exit_code, answer.get("passed"), bool(answer.get("reasons"))) not in (
            (0, True, False), (1, False, True)):
        raise StageStop(node, kind="step_answer", code="page_not_checked",
                        step_answer=done.stdout, remedy=(
                            f"the page check gave no usable answer for {page}: "
                            f"{answer.get('error') or scripts.said(done)}"))
    return answer


def green_gate(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Code step: the page check instead of the tests; a passed page brings its index along."""
    root = Path(state["workspace"])
    ledger = Ledger(env.run_dir, root)
    ledger.verify(GREEN_GATE)
    number = state.get("green_runs", 0) + 1
    index = env.work("page-index.md")
    answer = page_answer(env, GREEN_GATE, root, state["sources"][0], "--index", str(index))
    passed = answer["passed"] is True
    changed = state["changed_files"]
    if passed:
        content = read_bytes(index)
        if content is None:
            raise StageStop(GREEN_GATE, kind="step_answer", code="page_not_checked",
                            remedy=f"the page check passed but wrote no {INDEX}")
        ledger.write(GREEN_GATE, INDEX, content)
        if INDEX in status(root):
            changed = sorted({*changed, INDEX})
    runtime.record_step(env.store, env.run_id, GREEN_GATE, "code", attempt=number,
                        outcome="completed" if passed else "failed", output=answer)
    return {"green_runs": number, "checked_attempt": state.get("code_attempt", 0),
            "changed_files": changed,
            **gate_steps.gate_result(state, GREEN_GATE, passed, answer)}


def open_code_gate(env: RunEnv, state: BuildState) -> dict[str, Any]:
    """Gate step: ask after the redrafted page failed the page check too."""
    answer = state["code_gate_answer"] or {}
    return gate_steps.ask(
        env, state, stage=GREEN_GATE, node=GREEN_GATE, code="page_check_failed",
        number=state["green_runs"], answer=answer, consequences=_CONSEQUENCES,
        question=(f"The page check failed again for {state['ac_id']}: "
                  f"{json.dumps(answer.get('reasons'), ensure_ascii=False)[:1500]}. "
                  "Retry the check, redraft the page or cancel?"))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [python-coder]: New module. The ledger writes docs/INDEX.md instead of adopting the
#   script's file: a run killed between the two would have found a foreign change. (#BO-3500e-3)
# ====================================================================
