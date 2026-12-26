"""
MODULE: kernel.graphs.resuming.fingerprint
GOAL: Write the fingerprint of the route graph a run starts on to its record.
BUSINESS CONTEXT: ADR-084 section 9.5 / DK-900a-1. `resume` continues a run only on the route it
    started on.
ARCHITECTURE: The digest is kernel.graphs.routes.route_fingerprint. Written by a route's start
    entry, before the graph runs its first node.
"""

from __future__ import annotations

from kernel.contracts.base import utc_now
from kernel.graphs.routes import ROUTES, route_fingerprint
from kernel.persistence.base import RunRecordContended, RunStorePort

_ATTEMPTS = 5


def record_route(store: RunStorePort, run_id: str, name: str) -> None:
    """Record on a starting run the fingerprint of the installed route of this name.

    Raises:
        RunRecordContended: If the record kept changing while it was being written.
    """
    digest = route_fingerprint(ROUTES[name])
    for _ in range(_ATTEMPTS):
        record = store.get_run(run_id)
        updated = record.model_copy(update={"route_fingerprint": digest, "updated_at": utc_now()})
        if store.compare_and_update(updated, record.state_revision):
            return
    raise RunRecordContended(run_id)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: A planning and a build run record their route at the start.
#   (#DK-900f-2)
# ====================================================================
