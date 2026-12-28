"""
MODULE: kernel.graphs.resuming.failure
GOAL: Record on a run that the process driving it failed.
BUSINESS CONTEXT: DK-900e-1, DK-900e-1-iii. A run must never say running or waiting after what
    drove it gave up; the worker and the watching of a pull request record it the same way.
ARCHITECTURE: Writes the run record by compare-and-update and leaves a cancelled run alone.
    Loads no LangGraph.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

from kernel.contracts.base import sha256_hex, utc_now
from kernel.contracts.enums import RunStatus
from kernel.graphs.record_fields import started_change
from kernel.graphs.routes import Route
from kernel.persistence.base import NodeFailure
from kernel.persistence.run_store import FileRunStore

logger = logging.getLogger(__name__)

_ATTEMPTS = 5


def restartable_answer(
    registry: Mapping[str, Route], store: FileRunStore, run_id: str
) -> bool:
    """Say whether a failed continuation of this run can be continued again."""
    route = registry.get(store.get_run(run_id).route or "")
    return route is not None and route.restartable_answer


def fail_run(
    store: FileRunStore, run_id: str, code: str, remedy: str, *, restartable: bool = False,
    among: tuple[RunStatus, ...] = (RunStatus.RUNNING,),
) -> None:
    """Record the failure of a run that still stands `among` these states and is not cancelled."""
    for _ in range(_ATTEMPTS):
        record = store.get_run(run_id)
        if record.status not in among or record.cancel is not None:
            return
        node = record.route or "start"
        failure = NodeFailure(
            node=node, kind="crashed", code=code, attempt=1, handling="M3",
            restartable=restartable,
            input_fingerprint=f"sha256:{sha256_hex(f'{node} {record.subject_ids}')}",
            remedy=remedy)
        now = utc_now()
        change = started_change(now).model_copy(update={"why": remedy})
        updated = record.model_copy(update={
            "status": RunStatus.FAILED, "failure": failure, "updated_at": now,
            "last_status_change": change})
        if store.compare_and_update(updated, record.state_revision):
            return
    logger.warning("run %s kept changing; its failure %s is not recorded", run_id, code)


def record_worker_failure(
    registry: Mapping[str, Route], store: FileRunStore, run_id: str, exc: Exception,
    *, resumed: bool, log: str, among: tuple[RunStatus, ...] = (RunStatus.RUNNING,),
) -> None:
    """Record on a run that still stands `among` these states that its driving process failed.

    Args:
        registry: The routes; one says whether its failed continuation can be continued.
        store: The run store.
        run_id: The run.
        exc: What was raised.
        resumed: Whether the run was being continued.
        log: The file of the run's folder that tells more.
        among: The states a run is recorded as failed from.
    """
    # A ValueError is a refusal whose own text tells the person what to change.
    remedy = str(exc) if isinstance(exc, ValueError) else (
        f"{type(exc).__name__}; read {log} in the run's folder.")
    fail_run(store, run_id, "worker_failed", remedy, among=among,
             restartable=resumed and restartable_answer(registry, store, run_id))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-27 [python-coder]: Moved here from kernel.graphs.worker, which was full.
#   (#DK-900e-1-iii)
# ====================================================================
