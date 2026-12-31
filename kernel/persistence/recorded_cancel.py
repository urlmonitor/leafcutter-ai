"""
MODULE: kernel.persistence.recorded_cancel
GOAL: The one rule that keeps a recorded cancel: no later write changes it or the run's status.
BUSINESS CONTEXT: DK-900f-2-iii. A cancel and a continue of one run never both succeed, and a
    report from a process that started before the cancel changes nothing.
ARCHITECTURE: Both run stores call require_cancel_kept inside the locked step of
    compare_and_update, after the revision comparison (RunStorePort). A check before each
    status write would leave a gap between check and write. A refused write raises
    RunIsCancelled, which is no lost comparison and is never retried.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from kernel.contracts.enums import RunStatus
from kernel.persistence.base import RunRecord

logger = logging.getLogger(__name__)


class RunIsCancelled(RuntimeError):
    """A write would have changed the status or the recorded cancel of a cancelled run."""

    def __init__(self, run_id: str) -> None:
        """Build the message from the run id."""
        super().__init__(f"run {run_id} is cancelled; its recorded cancel stays")
        self.run_id = run_id


def require_cancel_kept(record: RunRecord, stored: RunRecord) -> None:
    """Refuse to replace a record that carries a cancel with one that does not keep it.

    Args:
        record: The record about to be written.
        stored: The record it replaces.

    Raises:
        RunIsCancelled: If `stored` has a cancel and `record` changes it, the last status
            change or the status cancelled.
    """
    if stored.cancel is None:
        return
    if (record.status, record.cancel, record.last_status_change) != (
            RunStatus.CANCELLED, stored.cancel, stored.last_status_change):
        raise RunIsCancelled(stored.run_id)


@contextmanager
def refused_when_cancelled(refusal: type[Exception]) -> Iterator[None]:
    """Turn a write refused for a recorded cancel into the caller's own refusal.

    Args:
        refusal: The exception type the caller refuses with.
    """
    try:
        yield
    except RunIsCancelled as exc:
        logger.warning("%s", exc)
        raise refusal(str(exc)) from exc


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-27 [python-coder]: The store refuses a write over a recorded cancel. (#DK-900f-2-iii)
# ====================================================================
