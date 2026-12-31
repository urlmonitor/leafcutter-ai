"""
MODULE: kernel.graphs.following.result
GOAL: A run's outcome, its steps in run order and its open failure.
BUSINESS CONTEXT: DK-900e-5. An agent session, Atlas and a terminal read the same result at no
    model cost. Usage figures and the baseline comparison wait for DK-900c.
ARCHITECTURE: Reads run-store files and step-run records only; never the checkpoint database,
    never LangGraph, and writes nothing. A refused read is tried again shortly, because a file
    being replaced can refuse one.
"""

from __future__ import annotations

import logging
from pathlib import Path
import time
from typing import Any

from kernel.graphs import run_control
from kernel.graphs.following.look import UNREADABLE_ERRORS, Look, look, unreadable
from kernel.graphs.run_list import relayed, sign_off
from kernel.persistence.base import RunRecord
from kernel.persistence.run_store import FileRunStore

logger = logging.getLogger(__name__)

_READS = 3
_RETRY_SECONDS = 0.05


def _failure(store: FileRunStore, record: RunRecord) -> dict[str, Any] | None:
    """Return the open failure as status shows it, with the step's own answer verbatim."""
    block = run_control.failure_block(store, record)
    if block is None or record.failure is None:
        return None
    return {**block, "step_answer": record.failure.step_answer}


def _read(store: FileRunStore, run_id: str) -> tuple[Look, list[dict[str, Any]] | None]:
    """Return the run and its steps (None for a decision run, as status has it).

    Raises:
        Refusal: run_unreadable, after the last try.
    """
    for attempt in range(1, _READS + 1):
        try:
            seen = look(store, run_id)
            steps = None
            if not seen.facts.is_decision:
                steps = run_control.recorded_steps(store.run_dir(run_id))
            break
        except UNREADABLE_ERRORS as exc:
            if attempt == _READS:
                raise unreadable(run_id, exc) from exc
            logger.warning("cannot read run %s, reading again: %s", run_id, type(exc).__name__)
            time.sleep(_RETRY_SECONDS)
    return seen, steps


def read_result(install_root: Path, run_id: str) -> dict[str, Any]:
    """Return the result of a run as it stands now.

    Args:
        install_root: The deployed .leafcutter install root.
        run_id: The run.

    Returns:
        dict: {run_id, outcome, steps, failure, reason}; outcome is one of the six run states;
            relayed_answers too if a session passed an answer on.

    Raises:
        Refusal: run_not_found, run_unreadable or the run root cannot be resolved.
    """
    store = run_control.open_run_store(install_root, run_id)
    seen, steps = _read(store, run_id)
    answer = {"run_id": run_id, "outcome": seen.state, "steps": steps,
              "failure": _failure(store, seen.facts.record), "reason": seen.reason,
              **relayed.shown(seen.facts)}
    return sign_off.closed(answer, sign_off.of(store, seen.facts.record))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [python-coder]: The answers a session passed on. (#DK-900f-1-v)
# - 2026-12-30 [frontend-coder]: A signed-off run is reported as such. (#BO-4600f-5)
# - 2026-12-25 [python-coder]: A refused read is tried again; a decision run has null steps and
#   carries its reason. (#DK-900e-5)
# - 2026-12-25 [python-coder]: The result without usage figures. (#DK-900e-5)
# ====================================================================
