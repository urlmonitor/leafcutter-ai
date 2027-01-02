"""
MODULE: kernel.graphs.workspace_steps.scripts
GOAL: Run one of the install's own step scripts, the same ones the fast lane runs, and read its
    one JSON answer.
BUSINESS CONTEXT: DK-900b-1 / DK-1300a-1. The shared scripts decide; no flow holds a second copy
    of their rules.
ARCHITECTURE: Argument lists, no shell. kernel.graphs.runtime.run_code_step gives no standard
    input, which some scripts need, so this wraps both.
"""

# criterion: DK-1300a-1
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
from kernel.graphs.workspace_steps.env import RunEnv, StageStop

logger = logging.getLogger(__name__)

FAST_LANE = "scripts/build_orchestration/fast_lane.py"
LINT = "scripts/commit_guardian/check_lint_gate.py"
TYPES = "scripts/build_orchestration/type_check.py"
SECONDS = 3900
#: The type check runs mypy at most twice, each run with its own limit inside the script.
TYPES_SECONDS = 1500
_TAIL = 1200


def call(
    env: RunEnv, node: str, script: str, arguments: Sequence[str], *, cwd: Path,
    stdin: str | None = None, variables: Mapping[str, str] | None = None,
    seconds: float = SECONDS,
) -> runtime.CodeStepAnswer:
    """Run one install script; a script that does not run or end stops the step."""
    path = env.install_root / script
    environment = {**os.environ, **(variables or {})}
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
# - 2027-01-02 [python-coder]: Moved out of build_run.scripts. (#DK-1300a-1)
# - 2027-01-02 [python-coder]: The type check of the pull request. (#DK-900b-1-xx)
# ====================================================================
