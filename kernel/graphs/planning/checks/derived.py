"""
MODULE: kernel.graphs.planning.checks.derived
GOAL: Run what writes to the stores at the end of a run, the approval step and the
    product-truth generator, in a copy of the workspace.
BUSINESS CONTEXT: DK-900d-1. Run in the workspace itself, whatever a person changed meanwhile
    would count as approved or generated and be committed.
ARCHITECTURE: The copy holds HEAD's stores; the run's files are written into it and the
    script runs there. The caller takes the copy's texts and writes them after its own check.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from kernel.graphs import runtime
from kernel.graphs.planning import workspace
from kernel.graphs.planning.checks import scripts, trial_copy
from kernel.graphs.planning.state import PlanningState, RunEnv


@contextmanager
def _copy_with_files(env: RunEnv, state: PlanningState) -> Iterator[Path]:
    """Yield a trial copy that holds the run's files."""
    root = Path(state["workspace"])
    with trial_copy.trial_copy(root, env.run_dir / trial_copy.FOLDER) as copy:
        for path, text in state["files"].items():
            workspace.write_text(copy / path, text)
        yield copy


def approved(
    env: RunEnv, state: PlanningState, script: Path,
) -> tuple[runtime.CodeStepAnswer, dict[str, str | None]]:
    """Run the store's approval step; return its answer and the run's files as it left them."""
    with _copy_with_files(env, state) as copy:
        answer = runtime.run_code_step(script, [
            "--ids", ",".join(state["ac_ids"]), "--priority", str(state["priority"]), "--json",
            "--ac-root", str(copy / workspace.AC_ROOT)], cwd=copy)
        return answer, {path: workspace.read_text(copy / path) for path in state["files"]}


def generated(env: RunEnv, state: PlanningState, node: str) -> dict[str, str | None]:
    """Return the further store files the generator derives from the approved ones.

    Raises:
        StageStop: If the generator fails.
    """
    if not (Path(state["workspace"]) / scripts.GENERATOR).is_file():
        return {}
    with _copy_with_files(env, state) as copy:
        scripts.run_truth_script(copy, node, scripts.GENERATOR, "product_truth_generate_failed")
        return {path: workspace.read_text(copy / path)
                for path in sorted(workspace.store_changes(copy)) if path not in state["files"]}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: The final save generates in a copy. (#DK-900d-1)
# - 2026-12-25 [python-coder]: The approval step runs in the copy as well. (#DK-900d-1)
# ====================================================================
