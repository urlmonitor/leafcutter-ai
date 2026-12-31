"""
MODULE: kernel.graphs.run_list.sign_off
GOAL: Read a person's sign-off of a run (manual_done.json) and show the run as settled by it.
BUSINESS CONTEXT: BO-4600f-5. Work a person finished by hand must stop looking as if it waited,
    without claiming that the run itself completed.
ARCHITECTURE: The file is written by hand into the run's folder; nothing here writes. A signed-off
    run is closed for every caller until the file is removed. The recorded state stays. Only a run
    at rest is signed off: not completed or cancelled, not held by a process.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from kernel.contracts.enums import RunStatus
from kernel.graphs.resuming import liveness
from kernel.persistence.base import RunRecord
from kernel.persistence.run_store import FileRunStore

logger = logging.getLogger(__name__)

SIGN_OFF_FILE = "manual_done.json"
_REQUIRED = ("marked_at", "reason")
_OPTIONAL = ("requirement", "pull_request", "commit")


def _text(value: Any) -> str | None:
    """Return a text that says something, else None."""
    return value if isinstance(value, str) and value.strip() else None


def read(run_dir: Path, run_id: str) -> dict[str, str | None] | None:
    """Return what the file says, or None without a usable file that names this run."""
    try:
        data = json.loads((run_dir / SIGN_OFF_FILE).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError) as exc:  # only the type: a parse error repeats the text
        logger.warning("run %s: %s cannot be read: %s", run_id, SIGN_OFF_FILE, type(exc).__name__)
        return None
    if not (isinstance(data, dict) and data.get("run_id") == run_id
            and all(_text(data.get(key)) for key in _REQUIRED)):
        logger.warning("run %s: %s is not a sign-off of this run", run_id, SIGN_OFF_FILE)
        return None
    return {key: _text(data.get(key)) for key in (*_REQUIRED, *_OPTIONAL)}


def of(store: FileRunStore, record: RunRecord, *, own_lock: bool = False
       ) -> dict[str, str | None] | None:
    """Return the sign-off that closes this run now, or None.

    Args:
        store: The run store.
        record: The run.
        own_lock: The caller holds one of the run's locks itself and has seen that no other
            process has the run.
    """
    signed = read(store.run_dir(record.run_id), record.run_id)
    if signed is None or record.status in (RunStatus.COMPLETED, RunStatus.CANCELLED):
        return None
    if record.status is RunStatus.RUNNING:
        return signed if liveness.alive(store, record) is False else None
    if not own_lock and liveness.busy(store.run_dir(record.run_id)):
        return None  # it is just being woken or started
    return signed


def closed_text(run_id: str) -> str:
    """Return the words of every refusal to act on a signed-off run."""
    return (f"Run {run_id} is signed off by hand, so it is closed. To open it again, remove "
            f"{SIGN_OFF_FILE} from the run's folder.")


def marked(store: FileRunStore, record: RunRecord, entry: dict[str, Any]) -> dict[str, Any]:
    """Return the entry, marked and waiting for nobody when the run is signed off."""
    signed = of(store, record)
    if signed is None:
        return entry
    return {**entry, "signed_off": signed, "waiting_for": None, "waiting_on": None,
            "failure": None}


def closed(answer: dict[str, Any], signed: dict[str, str | None] | None) -> dict[str, Any]:
    """Return a `wait` or `result` answer; signed off, it asks nothing and offers nothing."""
    if signed is None:
        return answer
    taken: dict[str, Any] = {"pending_interactions": [], "where_to_answer": None, "failure": None}
    return {**answer, **{key: value for key, value in taken.items() if key in answer},
            "signed_off": signed}


def settled(answer: dict[str, Any]) -> dict[str, Any]:
    """Return a status answer; a signed-off run offers no answer and no continuation."""
    if "signed_off" not in answer:
        return answer
    return {**answer, "pending_interactions": [], "where_to_answer": None,
            "resume_command": None, "can_continue": False, "failure": None}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [frontend-coder]: Closed for every caller; only a run at rest. (#BO-4600f-5)
# - 2026-12-30 [frontend-coder]: A run a person signed off by hand. (#BO-4600f-5)
# ====================================================================
