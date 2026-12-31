"""
MODULE: kernel.graphs.resuming.continuation
GOAL: What the new process of a continued run does: ready the workspace, then take up the
    checkpoint.
BUSINESS CONTEXT: DK-900f-2. The same run goes on from its last saved step; no saved step runs
    again.
ARCHITECTURE: A route's continue entry is (read_state, continue_run). A run whose process died
    before its graph saved anything is started as `run` would have started it: `start` does that.
    ADR-084 section 9.4 order: the route was checked by `resume`, the workspace is readied here,
    then the node.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from pathlib import Path

from kernel.contracts.enums import RunStatus
from kernel.graphs.answering.continuation import RunHeld
from kernel.graphs.resuming import liveness, workspace
from kernel.graphs.routes import Route
from kernel.persistence.base import RunNotFound
from kernel.persistence.run_store import FileRunStore

logger = logging.getLogger(__name__)

#: The worker's own argument for a continued run.
FLAG = "--continue"


def continue_run(
    registry: Mapping[str, Route], store: FileRunStore, run_id: str, install_root: Path,
    start: Callable[[], None],
) -> None:
    """Continue a stopped run from its checkpoint, or start it if it never saved a step.

    Only a run that says running is taken up: `resume` says so before it starts this process,
    so anything else means the run stopped since, and is left for somebody to ask again.

    Raises:
        RunHeld: If somebody else drives the run.
        workspace.WorkspaceUnavailable: If its workspace cannot take the step.
        LookupError: If the route of the run cannot be continued in this install.
    """
    record = store.get_run(run_id)
    if record.cancel is not None or record.status is not RunStatus.RUNNING:
        logger.warning("run %s is %s by now, nothing to continue", run_id, record.status.value)
        return
    if liveness.held(store.run_dir(run_id) / liveness.DRIVE_LOCK):
        message = f"run {run_id} is being driven by another process"
        raise RunHeld(message)
    route = registry.get(record.route or "") or next(
        (item for item in registry.values() if item.run_kind == record.run_kind), None)
    if route is None or route.load_continue is None:
        message = f"the route of run {run_id} cannot be continued in this install"
        raise LookupError(message)
    read_state, resume = route.load_continue()
    try:
        state = read_state(run_id, install_root=install_root)
    except RunNotFound:
        start()
        return
    workspace.ensure(install_root, Path(state["workspace"]), state.get("branch"))
    resume(run_id, install_root=install_root)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: The continued process of a route run. (#DK-900f-2)
# - 2026-12-26 [python-coder]: A late process leaves a run alone that stopped meanwhile. (#DK-900f-2)
# ====================================================================
