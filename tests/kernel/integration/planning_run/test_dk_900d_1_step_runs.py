"""DK-900d-1: step-run records in the run store, on disk and in memory (DK-900b-1's rules)."""

from __future__ import annotations

import json
from typing import Literal

import pytest

from kernel.persistence.base import RunRecord
from kernel.persistence.memory import MemoryRunStore
from kernel.persistence.run_store import FileRunStore

RUN_ID = "pf-20261224-57e9"


@pytest.fixture(params=["file", "memory"])
def store(request, tmp_path):
    made = FileRunStore(tmp_path) if request.param == "file" else MemoryRunStore()
    made.create_run(RunRecord(run_id=RUN_ID, root_task_id="task-57e9", run_kind="planning"))
    return made


def step(node_id: str, kind: Literal["model", "code", "gate"] = "code", **extra):
    from kernel.persistence.base import StepRun

    return StepRun(id=f"nr-{node_id}", node_id=node_id, node_kind=kind,
                   model_called=kind == "model", context_tokens=0, state_keys_read=[],
                   outcome="completed", **extra)


def test_step_runs_read_back_in_the_order_they_were_appended(store):
    # covers: DK-900d-1
    # angle: criterion
    """Appended faster than a file time can tell apart, and not in name order."""
    nodes = [f"node_{number:02d}" for number in (7, 3, 11, 0, 9, 1, 8, 2, 10, 4, 6, 5)]
    for node in nodes:
        store.append_step_run(RUN_ID, step(node))

    assert [found.node_id for found in store.read_step_runs(RUN_ID)] == nodes


def test_a_second_attempt_of_a_node_keeps_the_first(store):
    # covers: DK-900d-1
    # angle: boundary
    first = store.append_step_run(RUN_ID, step("author_po", "model"))
    second = store.append_step_run(RUN_ID, step("author_po", "model"))

    assert (first.attempt, second.attempt) == (1, 2)
    assert [found.attempt for found in store.read_step_runs(RUN_ID)] == [1, 2]


def test_a_model_step_keeps_its_usage_through_the_store(store):
    # covers: DK-900d-1
    # angle: seam
    from kernel.contracts.capability import Usage

    used = Usage.model_validate({"provider": "host", "input_tokens": 41, "output_tokens": 7,
                                 "calls": 1})
    store.append_step_run(RUN_ID, step("triage", "model", usage=[used]))

    (found,) = store.read_step_runs(RUN_ID)
    assert found.usage == [used] and found.model_called is True


def test_the_record_lands_in_the_decided_folder_layout(tmp_path):
    # covers: DK-900d-1
    # angle: real_artifact
    store = FileRunStore(tmp_path)
    store.create_run(RunRecord(run_id=RUN_ID, root_task_id="task-57e9"))

    store.append_step_run(RUN_ID, step("save_po"))

    path = tmp_path / "runs" / RUN_ID / "save_po" / "attempt-1" / "result.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert {key: saved[key] for key in ("id", "node_id", "node_kind", "model_called",
                                        "context_tokens", "state_keys_read", "outcome")} == {
        "id": "nr-save_po", "node_id": "save_po", "node_kind": "code", "model_called": False,
        "context_tokens": 0, "state_keys_read": [], "outcome": "completed"}
