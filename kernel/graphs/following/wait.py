"""
MODULE: kernel.graphs.following.wait
GOAL: Block until a run needs someone or has stopped, then say so once.
BUSINESS CONTEXT: DK-900e-3, DK-900e-3-i. A session that polls a run awake pays a model turn per
    step; one blocking command costs nothing while it waits. A stop must be neither missed nor
    told twice.
ARCHITECTURE: The store is opened once (opening it starts the location query), then the run's
    files are read once a second in this process: no process, thread or watcher, and a lock only
    for the instant it takes to see whether the run's process holds it. The first
    look is the check on entry, so a run that stopped before the wait started is reported at
    once. Nothing is written, so ending the wait leaves the run alone.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

from kernel.graphs import run_control
from kernel.graphs.following.look import UNREADABLE_ERRORS, Look, addressee, look, unreadable
from kernel.graphs.resuming import liveness
from kernel.graphs.run_list import sign_off
from kernel.persistence.run_store import FileRunStore

logger = logging.getLogger(__name__)

_INTERVAL_SECONDS = 1.0
#: Looks that may fail in a row: a file being replaced can refuse one read.
_FAILED_LOOKS = 5
#: Looks a recorded answer may wait for the run's status to follow. An answer is written just
#: before the status; a run still waiting after this was never continued, and that is a stop.
_SETTLING_LOOKS = 15
_NOT_CONTINUED = {
    "code": "answered_not_continued",
    "text": "The question of this run was answered, but the run was not continued.",
}


def _wake_up(
    install_root: Path, store: FileRunStore, seen: Look, process_alive: bool | None = None,
) -> dict[str, Any]:
    """Build the wake-up: nothing a session could answer with."""
    decision, run_id = seen.facts.is_decision, seen.facts.record.run_id
    pending = [{"interaction_id": packet.id,
                "addressee": addressee(packet, decision=decision)}
               for packet in seen.pending]
    where = None
    if seen.state == "waiting_human" and any(p["addressee"] == "person" for p in pending):
        where = run_control.where_to_answer(
            install_root, run_id, decision=decision)
    failure = None
    if seen.state == "failed":
        failure = run_control.failure_block(store, seen.facts.record)
    reason = dict(_NOT_CONTINUED) if seen.answer_on_its_way else seen.reason
    answer = {"run_id": run_id, "status": seen.state, "pending_interactions": pending,
              "where_to_answer": where, "failure": failure, "reason": reason,
              "process_alive": process_alive}
    signed = sign_off.of(store, seen.facts.record)
    return sign_off.closed(answer, signed)


def wait_for_stop(install_root: Path, run_id: str) -> dict[str, Any]:
    """Return the wake-up of a run as soon as it is not running, or its process is gone.

    Args:
        install_root: The deployed .leafcutter install root.
        run_id: The run.

    Returns:
        dict: {run_id, status, pending_interactions, where_to_answer, failure, reason,
            process_alive}; process_alive is False for a run whose process is gone.

    Raises:
        Refusal: run_not_found, run_unreadable or the run root cannot be resolved.
    """
    store = run_control.open_run_store(install_root, run_id)
    failed = settling = 0
    while True:
        try:
            seen = look(store, run_id)
            lives = liveness.alive(store, seen.facts.record)
        except UNREADABLE_ERRORS as exc:
            failed += 1
            if failed >= _FAILED_LOOKS:
                raise unreadable(run_id, exc) from exc
            logger.warning("cannot read run %s, looking again: %s", run_id, type(exc).__name__)
        else:
            failed = 0
            settling = settling + 1 if seen.answer_on_its_way else 0
            settled = not seen.answer_on_its_way or settling > _SETTLING_LOOKS
            if (seen.state != "running" and settled) or lives is False:
                return _wake_up(install_root, store, seen, lives)
        time.sleep(_INTERVAL_SECONDS)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [frontend-coder]: A signed-off run is reported as such. (#BO-4600f-5)
# - 2026-12-26 [python-coder]: A wait ends when the run's process is gone. (#DK-900f-2)
# - 2026-12-25 [python-coder]: A never continued run is reported after 15 looks and says why.
#   (#DK-900e-3)
# - 2026-12-25 [python-coder]: A one-second poll of the run's files; no file watcher, so nothing
#   is left behind and every platform behaves alike. (#DK-900e-3) (#DK-900e-3-i)
# ====================================================================
