"""
MODULE: tests.kernel.run_view_support
GOAL: Recorded run folders that carry what the runner records for the run list: route, subject,
    step list and criteria ids (BO-4600f-1, BO-4600f-2).
BUSINESS CONTEXT: The step lists of the criteria's runs are read verbatim from the approved mock
    data, so the figures under test are the ones the Product Owner saw.
ARCHITECTURE: Records are written with the real FileRunStore; the new fields are added to the
    serialized run.json. Field names follow the mock data: `subject`, `steps` (id, label,
    actor_kind, status), `ac_ids`; `route` is the registered route name.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from kernel.contracts.enums import RunStatus
from kernel.persistence.base import NodeFailure
from kernel.persistence.run_store import FileRunStore
from tests.kernel.run_list_support import ROOT, write_question, write_run

MOCK_DATA = ROOT / "docs" / "product-truth" / "mock-data" / "leafcutter" / "work-hub.mock.json"

HUB = "human-work-hub-20261222"
BUILD = "pf-tq-700-run-tests-20261221"
NO_SUBJECT = "pf-20261222-c5b1"
BROKEN = "pf-20261025-x0c9"

HUB_SUBJECT = "human work hub in Atlas"
BUILD_SUBJECT = "one shared test-run step (TQ-700)"
HUB_NAME = f"Plan: {HUB_SUBJECT}"
BUILD_NAME = f"Build: {BUILD_SUBJECT}"


def mock_steps(run_id: str) -> list[dict[str, Any]]:
    """Return the step list of a mock run record, as the runner records it."""
    records = json.loads(MOCK_DATA.read_text(encoding="utf-8"))["entities"]["WorkflowRun"]
    (record,) = [r for r in records["records"] if r["id"] == run_id]
    return [{key: step[key] for key in ("id", "label", "actor_kind", "status")}
            for step in record["steps"]]


def steps_of(*statuses: str) -> list[dict[str, Any]]:
    """Return a recorded step list with one code step per status."""
    return [{"id": f"step-{number}", "label": f"Step {number}", "actor_kind": "deterministic",
             "status": status} for number, status in enumerate(statuses)]


def failure(*, restartable: bool, **fields: Any) -> dict[str, Any]:
    """Return an open failure as it is serialized into run.json."""
    given = {"node": "author-ba", "kind": "provider_unavailable", "code": "provider_unavailable",
             "attempt": 1, "handling": "M3", "input_fingerprint": "sha256:00",
             "remedy": "Sign in to the provider, then continue the run.", **fields}
    return NodeFailure(restartable=restartable, **given).model_dump(mode="json")


def write_hub(log_root: Path) -> FileRunStore:
    """Write the planning run that waits for the person at the mock data review."""
    store = write_run(
        log_root, HUB, RunStatus.WAITING_HUMAN, route="plan-feature", run_kind="planning",
        subject=HUB_SUBJECT, steps=mock_steps(HUB))
    write_question(store, HUB)
    return store


def write_build(log_root: Path) -> FileRunStore:
    """Write the running build run of TQ-700."""
    return write_run(
        log_root, BUILD, RunStatus.RUNNING, route="build-feature", run_kind="build",
        subject=BUILD_SUBJECT, steps=mock_steps(BUILD))


def write_no_subject(log_root: Path, **extra: Any) -> FileRunStore:
    """Write the planning run that was started without a recorded subject."""
    return write_run(
        log_root, NO_SUBJECT, RunStatus.RUNNING, route="plan-feature", run_kind="planning",
        steps=mock_steps(NO_SUBJECT), **extra)


def write_cut_off(log_root: Path) -> None:
    """Write a run.json that was cut off while it was written."""
    folder = log_root / "runs" / BROKEN
    folder.mkdir(parents=True)
    (folder / "run.json").write_text('{"run_id": "pf-20261025-x0c9", "root_ta',
                                     encoding="utf-8")


def entries(listing: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return {run_id: entry} of a list answer."""
    return {entry["run_id"]: entry for entry in listing["runs"]}


def readable(listing: dict[str, Any], run_id: str) -> dict[str, Any]:
    """Return the entry of a run whose record must be accepted."""
    entry = entries(listing)[run_id]
    assert "unreadable" not in entry["markers"], (
        f"the recorded fields of {run_id} are not accepted by the run record: {entry['reason']}")
    return entry


def progress(done: int, total: int) -> dict[str, Any]:
    """Return the progress object of a list entry."""
    return {"done": done, "total": total, "unit": "steps"}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [test-writer]: Red-first support for the run list's name, progress and
#   criteria ids. (#BO-4600f-1) (#BO-4600f-2)
# ====================================================================
