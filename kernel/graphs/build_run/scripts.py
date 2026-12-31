"""
MODULE: kernel.graphs.build_run.scripts
GOAL: Run the install's own step scripts, the same ones the fast lane runs, and read their
    one JSON answer.
BUSINESS CONTEXT: DK-900b-1. Gates, claim, changelog, commit, catch-up and push are decided by
    the shared scripts; the run holds no second copy of their rules.
ARCHITECTURE: Argument lists, no shell. kernel.graphs.runtime.run_code_step gives no standard
    input, which the wrong-version gate and the changelog helper need, so this wraps both.
"""

# criterion: DK-900b-1-ix
# criterion: DK-900b-1-x
from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

from kernel.graphs import runtime
from kernel.graphs.build_run.request import StageStop
from kernel.graphs.build_run.state import RunEnv

logger = logging.getLogger(__name__)

FAST_LANE = "scripts/build_orchestration/fast_lane.py"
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
LINT = "scripts/commit_guardian/check_lint_gate.py"
DENSITY = "scripts/commit_guardian/check_folder_density.py"
EXISTING_TESTS = "scripts/build_orchestration/existing_tests.py"
NEEDED = (FAST_LANE, WV_WRITER, WV_RUNNER, WV_GATE, EMIT, KNOWLEDGE, COMMIT, SYNC,
          SYNC_ANSWER, OPEN_PR, MERGE, PAGE_CHECK, LINT, DENSITY, EXISTING_TESTS)
_SECONDS = 3900
# The wrong-version step's overall limit, and the longer wait for its answer (DK-900b-1-vi).
_WV_LIMIT_SECONDS = 14400
_WV_WAIT_SECONDS = 14700
_TAIL = 1200


def call(
    env: RunEnv, node: str, script: str, arguments: Sequence[str], *, cwd: Path,
    stdin: str | None = None, variables: Mapping[str, str] | None = None,
) -> runtime.CodeStepAnswer:
    """Run one install script; a script that does not run or end stops the step."""
    path = env.install_root / script
    seconds = _SECONDS
    environment = {**os.environ, **(variables or {})}
    if script == WV_GATE:
        arguments = [*arguments, "--limit-seconds", str(_WV_LIMIT_SECONDS)]
        seconds = _WV_WAIT_SECONDS
    try:
        if stdin is None:
            return runtime.run_code_step(path, list(arguments), cwd=cwd, timeout=seconds,
                                         env=environment)
        done = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(path), *arguments], cwd=cwd, input=stdin,
            capture_output=True, encoding="utf-8", errors="replace", timeout=seconds,
            check=False, env=environment)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("%s did not run: %s", script, exc)
        raise StageStop(node, kind="step_answer", code="script_did_not_run",
                        remedy=f"{script} did not run: {exc}") from exc
    try:
        answer = json.loads(done.stdout)
    except ValueError:
        logger.debug("%s gave no JSON answer", script)
        answer = None
    return runtime.CodeStepAnswer(done.returncode, answer, done.stdout, done.stderr)


def said(done: runtime.CodeStepAnswer) -> str:
    """The end of what a script said, for a person."""
    return (done.stderr.strip() or done.stdout.strip())[-_TAIL:] or f"exit {done.exit_code}"


def answer_of(node: str, script: str, done: runtime.CodeStepAnswer) -> dict[str, Any]:
    """Return the script's JSON object, or stop with what it said."""
    if not isinstance(done.answer, dict):
        raise StageStop(node, kind="step_answer", code="no_answer",
                        remedy=f"{script} gave no answer: {said(done)}",
                        step_answer=done.stdout)
    return done.answer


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
# ====================================================================
