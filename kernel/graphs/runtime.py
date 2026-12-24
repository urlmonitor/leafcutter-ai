"""
MODULE: kernel.graphs.runtime
GOAL: Record on a run the workspace the workspace maker gave it.
BUSINESS CONTEXT: BO-4600f-3. A workspace the maker has cleared can only be named later if the
    run recorded it when it got it.
ARCHITECTURE: Writes run.json through RunStorePort. Branch and folder are taken from the maker's
    answer and are never rebuilt from the slug.
"""

from __future__ import annotations

from typing import Any

from kernel.contracts.base import utc_now
from kernel.persistence.base import RecordedWorkspace, RunStorePort

_ATTEMPTS = 5


class MakerAnswerNotOk(ValueError):
    """The maker's answer is not ok, so it names no workspace."""

    def __init__(self, status: Any) -> None:
        super().__init__(f"the maker answer is not ok: {status!r}")


class RunRecordContended(RuntimeError):
    """The run record kept changing while a workspace was being written to it."""

    def __init__(self, run_id: str) -> None:
        super().__init__(f"run {run_id} changed while its workspace was being recorded")


def record_workspace(
    run_store: RunStorePort, run_id: str, maker_answer: dict[str, Any]
) -> None:
    """Append the workspace of an ok maker answer to the run record (once per kind and slug).

    Args:
        run_store: The run store holding the run.
        run_id: The run that got the workspace.
        maker_answer: The maker's answer object of `ensure` or `locate`.

    Raises:
        ValueError: If the answer is not ok; it then names no workspace.
        RuntimeError: If the record kept changing while it was being written.
    """
    if maker_answer.get("status") != "ok":
        raise MakerAnswerNotOk(maker_answer.get("status"))
    workspace = RecordedWorkspace(
        kind=maker_answer["kind"], slug=maker_answer["slug"], branch=maker_answer["branch"],
        path=maker_answer["workspace_path"])
    for _ in range(_ATTEMPTS):
        record = run_store.get_run(run_id)
        recorded = list(record.workspaces or [])
        if any((w.kind, w.slug) == (workspace.kind, workspace.slug) for w in recorded):
            return
        updated = record.model_copy(
            update={"workspaces": [*recorded, workspace], "updated_at": utc_now()})
        if run_store.compare_and_update(updated, record.state_revision):
            return
    raise RunRecordContended(run_id)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder]: Workspaces are recorded from the maker's answer. (#BO-4600f-3)
# ====================================================================
