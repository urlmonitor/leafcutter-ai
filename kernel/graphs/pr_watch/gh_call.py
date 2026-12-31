"""
MODULE: kernel.graphs.pr_watch.gh_call
GOAL: Run one `gh` command within a time limit that holds.
BUSINESS CONTEXT: DK-900b-1-i, DK-900e-1-iii. A hanging call to GitHub must count as not
    readable, never keep a run or its watcher waiting for ever.
ARCHITECTURE: The child gets its own process group and is killed with everything it started,
    as the shared review step does (templates/scripts/open_pr_session.py): a grandchild that
    keeps the pipes open would otherwise outlast the limit, on Windows above all.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import logging
import os
import signal
import subprocess

logger = logging.getLogger(__name__)

_REAP_SECONDS = 5


def _kill_tree(child: subprocess.Popen[str]) -> None:
    """End the child and everything it started, then reap it; bounded, never raises."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(child.pid)], capture_output=True,
                           check=False, timeout=_REAP_SECONDS)
        else:
            os.killpg(child.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("cannot kill the process tree of %s: %s", child.pid, exc)
        child.kill()
    try:
        child.communicate(timeout=_REAP_SECONDS)
    except subprocess.TimeoutExpired as exc:
        logger.warning("child %s still holds its pipes after the kill: %s", child.pid, exc)


def run_gh(
    args: Sequence[str], env: Mapping[str, str], timeout_seconds: float,
) -> subprocess.CompletedProcess[str]:
    """Run gh with no standard input and return what it said.

    Raises:
        subprocess.TimeoutExpired: After the process tree was killed.
        OSError: If gh cannot be started.
    """
    group = ({"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
             if os.name == "nt" else {"start_new_session": True})
    try:
        child = subprocess.Popen(
            ["gh", *args], env=dict(env), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", **group)
    except OSError as exc:
        logger.warning("cannot start gh: %s", exc)
        raise
    try:
        out, err = child.communicate(timeout=timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        logger.warning("gh did not answer in time: %s", exc)
        _kill_tree(child)
        raise
    return subprocess.CompletedProcess(child.args, child.returncode, out, err)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: The time limit kills the whole process tree. (#DK-900b-1-i)
# ====================================================================
