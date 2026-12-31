"""BO-4600f-1: recording progress never harms a run. The progress write (subject, step list,
criteria ids) is made to fail at the run store; the run must go on as if it had not."""

from __future__ import annotations

from typing import Any

import pytest

from kernel.persistence.run_store import FileRunStore
from tests.kernel.integration.build_run import _support as build
from tests.kernel.integration.planning_run import _support as planning
from tests.kernel.integration.run_view import _support as sup

pytestmark = pytest.mark.shared_layout_reader

_PROGRESS = {"subject", "steps", "ac_ids"}
_FAULTS = ("oserror", "lock_timeout", "contended")


def _progress_only(store: FileRunStore, record: Any) -> bool:
    """Say whether this write changes nothing but the run list's progress fields."""
    stored = store.get_run(record.run_id).model_dump(mode="json")
    new = record.model_dump(mode="json")
    changed = {key for key in {*stored, *new} if stored.get(key) != new.get(key)}
    changed -= {"updated_at", "state_revision"}
    return bool(changed) and changed <= _PROGRESS


def _break_progress_writes(monkeypatch: Any, fault: str) -> list[str]:
    """Make every progress-only write fail; return the list that grows with each failure."""
    fired: list[str] = []
    real_compare = FileRunStore.compare_and_update
    real_update = FileRunStore.update_run

    def fail(run_id: str) -> bool:
        fired.append(run_id)
        if fault == "oserror":
            raise PermissionError("replacing run.json is refused")
        if fault == "lock_timeout":
            raise TimeoutError("could not lock run.lock")
        return False  # the record "keeps changing": RunRecordContended after the attempts

    def compare(store: FileRunStore, record: Any, revision: int) -> bool:
        if _progress_only(store, record):
            return fail(record.run_id)
        return real_compare(store, record, revision)

    def update(store: FileRunStore, record: Any) -> None:
        if _progress_only(store, record):
            fail(record.run_id)
            return
        real_update(store, record)

    monkeypatch.setattr(FileRunStore, "compare_and_update", compare)
    monkeypatch.setattr(FileRunStore, "update_run", update)
    return fired


@pytest.mark.parametrize("fault", _FAULTS)
def test_build_run_goes_on_when_recording_progress_fails(
    shared_reference_layout, tmp_path_factory, monkeypatch, fault,
):
    # covers: BO-4600f-1
    # angle: failure
    project = sup.build_project(shared_reference_layout, tmp_path_factory, monkeypatch)
    fired = _break_progress_writes(monkeypatch, fault)

    outcome = build.start(project)

    assert fired, "no progress write was attempted: the fault was not exercised"
    assert (outcome.status, project.record().failure) == ("waiting_host", None)
    assert project.nodes() == [node for node, _ in build.ORDER[:-2]]
    assert len(project.calls) == len(build.MODEL_STEPS), "no model step was paid twice"
    assert len(project.step_calls("open_pr")) == 1
    assert build.notify(project, 6, merged=True).status == "completed"


@pytest.mark.parametrize("fault", _FAULTS)
def test_planning_run_resumes_after_an_answer_when_recording_progress_fails(
    shared_reference_layout, tmp_path_factory, monkeypatch, fault,
):
    # covers: BO-4600f-1
    # angle: failure
    project = sup.planning_project(shared_reference_layout, tmp_path_factory, monkeypatch)
    outcome = planning.start(project)
    assert outcome.gate.stage == "mockdata"
    fired = _break_progress_writes(monkeypatch, fault)

    outcome = planning.answer(project, outcome)

    assert fired, "no progress write was attempted: the fault was not exercised"
    assert (outcome.status, outcome.gate and outcome.gate.stage, project.record().failure) == (
        "waiting_human", "po", None)
    assert project.roles().count("product-owner") == 1
    assert project.model_steps().count("author_mockdata") == 1
    assert project.commits(), "the approved stage was saved"
