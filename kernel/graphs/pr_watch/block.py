"""
MODULE: kernel.graphs.pr_watch.block
GOAL: The `watch` block of a run in the run list and the status, starting an interrupted
    watching again.
BUSINESS CONTEXT: DK-900e-1-iii and DK-900e-1-iv. A restart of the computer ends the watching;
    the next look at the runs shows that and starts it again.
ARCHITECTURE: Whether a run is watched is what the watcher's lock (watcher.LOCK_FILE) says, looked at without waiting and
    let go at once. One request starts at most START_LIMIT watchings, so a list with many
    interrupted runs stays quick; a Python without LangGraph starts none. `started_again` says
    that this request started a watching process: of two requests at once both may say so,
    and only one of the processes keeps the lock. It talks to GitHub never and writes nothing
    to the run. Loads no LangGraph.
    kernel.graphs.run_control imports it late, because the watcher imports run_control.
"""

from __future__ import annotations

import logging
from pathlib import Path
import subprocess
from typing import Any

from kernel.graphs import run_control
from kernel.graphs.pr_watch import watcher
from kernel.graphs.pr_watch.wake import awaited
from kernel.persistence.base import RunRecord
from kernel.persistence.fsutil import file_lock

logger = logging.getLogger(__name__)

START_LIMIT = 5


def _is_free(lock: Path) -> bool:
    """Say whether nobody holds the watch lock, without waiting for it or keeping it."""
    if not lock.is_file():
        return True
    try:
        with file_lock(lock, timeout=0):
            return True
    except TimeoutError:  # the normal case of a watched run
        logger.debug("%s is held", lock)
        return False


def _not_starting(started: list[str]) -> str | None:
    """Return why this request starts no further watching, or None."""
    if len(started) >= START_LIMIT:
        return (f"Not watched yet: one request starts at most {START_LIMIT} watchings; the next "
                "list starts more.")
    return watcher.missing_langgraph()


def watch_block(
    run_dir: Path, record: RunRecord, install_root: Path, started: list[str],
) -> dict[str, Any] | None:
    """Return the block of a run that waits for its pull request, else None.

    Args:
        run_dir: The folder of the run.
        record: The run.
        install_root: The deployed .leafcutter install root.
        started: The runs this request has started a watching for; the run is added.
    """
    if not awaited(run_dir, record):
        return None
    saved = watcher.read_state(run_dir)
    last = saved.get("last_look_at")
    block: dict[str, Any] = {
        "last_look_at": last, "unreadable": saved.get("unreadable"),
        "setting_problem": saved.get("setting_problem"),
        "wake_failed": saved.get("wake_failed"), "watched": True,
        "interrupted": False, "started_again": False, "not_watched_reason": None}
    try:
        if not _is_free(run_dir / watcher.LOCK_FILE):
            return block
        block["interrupted"] = last is not None
        reason = _not_starting(started)
        if reason:
            return {**block, "watched": False, "not_watched_reason": reason}
        watcher.start_watching(record.run_id, install_root=install_root, run_dir=run_dir)
    except (run_control.Refusal, OSError, ValueError, subprocess.SubprocessError) as exc:
        logger.warning("run %s is not watched: %s", record.run_id, exc)
        return {**block, "watched": False,
                "not_watched_reason": f"The watching could not be started: {exc}"}
    started.append(record.run_id)
    return {**block, "started_again": True}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [frontend-coder]: No watch block for a signed-off run. (#BO-4600f-5)
# - 2026-12-26 [python-coder]: List and status show the watching and start it again.
#   (#DK-900e-1-iv)
# - 2026-12-26 [python-coder]: One request starts at most five; none without LangGraph.
#   (#DK-900e-1-iv)
# ====================================================================
