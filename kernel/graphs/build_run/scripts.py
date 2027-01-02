"""
MODULE: kernel.graphs.build_run.scripts
GOAL: The install's own step scripts a build run needs, the same ones the fast lane runs, and
    their time limits.
BUSINESS CONTEXT: DK-900b-1. Gates, claim, changelog, commit, catch-up and push are decided by
    the shared scripts; the run holds no second copy of their rules.
ARCHITECTURE: The call itself is workspace_steps.scripts, which the test block uses too.
"""

# criterion: DK-900b-1-ix
# criterion: DK-900b-1-x
from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from kernel.graphs import runtime
from kernel.graphs.workspace_steps import scripts as shared
from kernel.graphs.workspace_steps.env import RunEnv
from kernel.graphs.workspace_steps.scripts import FAST_LANE, LINT, TYPES, answer_of, said

__all__ = ["FAST_LANE", "LINT", "NEEDED", "TYPES", "answer_of", "call", "said"]

WV_WRITER = "scripts/build_orchestration/wrong_version_writer.py"
WV_RUNNER = "scripts/build_orchestration/wrong_version_runner.py"
WV_GATE = "scripts/build_orchestration/wrong_version_gate.py"
EMIT = "scripts/changelog/emit_entry.py"
KNOWLEDGE = "scripts/knowledge/completion_routing_cli.py"
COMMIT = "scripts/commit_changes.py"
SYNC = "scripts/sync_with_main.py"
SYNC_ANSWER = "scripts/sync_with_main_answer.py"
OPEN_PR = "scripts/open_pr.py"
MERGE = "scripts/merge_pr.py"
PAGE_CHECK = "scripts/build_orchestration/page_check.py"
DENSITY = "scripts/commit_guardian/check_folder_density.py"
EXISTING_TESTS = "scripts/build_orchestration/existing_tests.py"
NEEDED = (FAST_LANE, WV_WRITER, WV_RUNNER, WV_GATE, EMIT, KNOWLEDGE, COMMIT, SYNC,
          SYNC_ANSWER, OPEN_PR, MERGE, PAGE_CHECK, LINT, DENSITY, EXISTING_TESTS, TYPES)
# The wrong-version step's overall limit, and the longer wait for its answer (DK-900b-1-vi).
_WV_LIMIT_SECONDS = 14400
_WV_WAIT_SECONDS = 14700


def call(
    env: RunEnv, node: str, script: str, arguments: Sequence[str], *, cwd: Path,
    stdin: str | None = None, variables: Mapping[str, str] | None = None,
) -> runtime.CodeStepAnswer:
    """Run one install script; the wrong-version step gets its own, longer limit."""
    seconds: float = shared.SECONDS
    if script == WV_GATE:
        arguments = [*arguments, "--limit-seconds", str(_WV_LIMIT_SECONDS)]
        seconds = _WV_WAIT_SECONDS
    return shared.call(env, node, script, arguments, cwd=cwd, stdin=stdin, variables=variables,
                       seconds=seconds)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 12:00 [python-coder]: One way to run a shared step script. (#DK-900b-1)
# - 2026-12-28 [python-coder]: The shared merge step. (#BO-4600i-1-vii)
# - 2026-12-29 [python-coder]: The wrong-version step gets four hours. (#DK-900b-1-vi)
# - 2026-12-30 [python-coder]: The page check. (#BO-3500e-3)
# - 2026-12-31 [python-coder]: The lint check of the commit is a needed script. (#DK-900b-1-ix)
# - 2026-12-31 [python-coder]: The folder check of the commit is a needed script, and a call
#   can add environment variables. (#DK-900b-1-x)
# - 2026-12-31 [python-coder]: The existing-tests script is a needed script. (#DK-900b-1-xii)
# - 2027-01-02 [python-coder]: The call of a script moved to workspace_steps.scripts; the list and
#   the limits stay. (#DK-1300a-1)
# - 2027-01-02 [python-coder]: The type check is a needed script. (#DK-900b-1-xx)
# ====================================================================
