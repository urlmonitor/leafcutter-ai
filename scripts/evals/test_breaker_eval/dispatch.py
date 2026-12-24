"""
MODULE: scripts/evals/test_breaker_eval/dispatch.py
GOAL: Build the live input of a test-breaker row and prepare the reply file it names.
BUSINESS CONTEXT: TQ-500g-1-xxxvii. The agent gets the inputs the build route gives it (work key,
    repo_root, requirement ids, named wrong versions, optional reply_file) and nothing the row
    scores, so the eval cannot hand the agent its answer.
ARCHITECTURE: ``build_dispatch_input(row, sandbox)`` is called by produced_tests_mode.row_input
    through the ``input_builder`` config key, after the base commit of the sandbox. As the list
    step does, it creates the empty reply file; a path below a regular file is the unwritable case
    and nothing is created there. A file that cannot be created raises SandboxError.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import produced_tests_runs as runs

logger = logging.getLogger("run_agent_eval")


def _create_reply_file(target: Path) -> None:
    """Create the empty reply file, unless a parent of *target* is a regular file (the unwritable case)."""
    if any(parent.is_file() for parent in target.parents):
        return
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"")
    except OSError as exc:
        logger.warning("cannot create the reply file %s: %s", target, exc)
        msg = f"cannot create the reply file {target}: {exc}"
        raise runs.SandboxError(msg) from exc


def build_dispatch_input(row: dict, sandbox: Path, expected_field: str = "expected") -> str:
    """The text test-breaker is asked for *row*: its dispatch inputs, with paths inside *sandbox*."""
    expected = row[expected_field]
    wrong_versions = [{"name": name, "in_scope_files": expected["in_scope_files"]} for name in expected["names"]]
    lines = [
        row["input"],
        f"work_key: {expected['work_key']}",
        f"repo_root: {sandbox.as_posix()}",
        f"requirement_ids: {json.dumps(expected['requirement_ids'])}",
        f"wrong_versions: {json.dumps(wrong_versions)}",
    ]
    reply_file = expected.get("reply_file")
    if reply_file:
        target = sandbox / reply_file
        _create_reply_file(target)
        lines.append(f"reply_file: {target.as_posix()}")
    return "\n".join(lines) + "\n"


# DECISION HISTORY
# ================================================================================
# - 2026-12-24 09:07 [python-coder]: The request holds only the dispatch inputs, so the eval cannot hand the agent its answer. (#TICKETLESS reason=fast-lane-build-TQ-500g-1-xxxvii)
