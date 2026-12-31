"""DK-900f-2-iii: which of the two is refused, what it says and what it leaves behind."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.answer import _race
from tests.kernel.integration.planning_run.answer import _support as ans
from tests.kernel.integration.planning_run.answer.test_dk_900f_2_iii_race import (
    recorded_unapplied,
)
from tests.kernel.run_list_support import snapshot

pytestmark = pytest.mark.shared_layout_reader


def cancel_command(run: ans.Waiting) -> None:
    """The real `cancel` command, confirmed at the terminal."""
    proof = _race.cancel_proof(run.config_dir, run.run_id)
    code, answer = run.command("cancel", run.run_id, "--channel", "terminal", "--proof", proof)
    assert (code, answer.get("status")) == (0, "cancelled"), answer


@pytest.mark.parametrize("entry", ["continue_planning_run", "resume_planning_run"])
def test_continue_and_resume_after_the_cancel_are_refused_before_any_step_or_call(waiting, entry):
    # covers: DK-900f-2-iii
    # angle: discrimination
    """The cancel lands after every check of the entry, just before its write of running."""
    run = waiting("ba")
    graph = sup.graph()
    if entry == "continue_planning_run":
        recorded_unapplied(run)
        refusals: tuple = (graph.PlanningRefused,)

        def go() -> object:
            return graph.continue_planning_run(run.run_id, install_root=run.project.install)
    else:
        # The requirement says each entry raises its own refusal type, its test design says
        # PlanningRefused for both: either of the two is taken here.
        refusals = (graph.DecisionRefused, graph.PlanningRefused)

        def go() -> object:
            return sup.answer(run.project, run.outcome)
    steps, commits = run.node_ids(), run.project.commits()
    roles, drafts = run.project.roles(), snapshot(Path(run.outcome.gate.draft_dir))
    saved: list = []

    def cancel(*_: object) -> None:
        cancel_command(run)
        saved.append(_race.kept(run.run_dir()))

    fired = _race.before_running_write(run.monkeypatch, cancel)

    with pytest.raises(refusals) as refused:
        go()

    assert fired == [run.run_id]
    text = str(refused.value).lower()
    assert "cancel" in text and "nothing was" not in text, text
    assert run.node_ids() == steps and run.project.roles() == roles
    assert run.project.commits() == commits
    assert snapshot(Path(run.outcome.gate.draft_dir)) == drafts
    assert _race.kept(run.run_dir()) == saved[0] and run.record().status.value == "cancelled"


def test_the_resume_command_starts_nothing_for_the_waiting_or_the_cancelled_run(waiting):
    # covers: DK-900f-2-iii
    # angle: boundary
    """`leafcutter resume` (DK-900f-2) is no way past a cancel from the Given state."""
    run = waiting("ba")
    recorded_unapplied(run)
    steps = run.node_ids()

    code, before = run.command("resume", run.run_id)
    cancel_command(run)
    saved = _race.kept(run.run_dir())
    after_code, after = run.command("resume", run.run_id)

    assert (code, before["reason"]["code"]) == (2, "run_waits_for_answer"), before
    assert (after_code, after["reason"]["code"]) == (2, "run_cancelled"), after
    assert _race.kept(run.run_dir()) == saved
    assert run.node_ids() == steps and run.worker_calls() == []


def test_cancel_that_loses_to_a_continue_names_running_and_leaves_no_trace(waiting):
    # covers: DK-900f-2-iii
    # angle: discrimination
    """The continue is recorded before the cancel's write, and the run waits again at once."""
    from kernel.contracts.enums import RunStatus
    from kernel.graphs import runtime
    from kernel.persistence.run_store import FileRunStore

    run = waiting("ba")
    recorded_unapplied(run)
    real_write, real_get = FileRunStore.compare_and_update, FileRunStore.get_run
    state = {"continued": False, "waits_again": False, "busy": False}

    def write(store, record, expected_revision):
        if record.status is RunStatus.CANCELLED and not state["continued"]:
            runtime.set_run_status(store, run.run_id, RunStatus.RUNNING, "continued")
            state["continued"] = True
        outer, state["busy"] = state["busy"], True  # the write reads under the run's lock
        try:
            return real_write(store, record, expected_revision)
        finally:
            state["busy"] = outer

    def get(store, run_id):
        found = real_get(store, run_id)
        if state["continued"] and not state["waits_again"] and not state["busy"] \
                and found.status is RunStatus.RUNNING:
            state["busy"] = True
            runtime.set_run_status(store, run_id, RunStatus.WAITING_HUMAN, "asked: gate_itpo")
            state.update(busy=False, waits_again=True)
        return found

    run.monkeypatch.setattr(FileRunStore, "compare_and_update", write)
    run.monkeypatch.setattr(FileRunStore, "get_run", get)
    proof = _race.cancel_proof(run.config_dir, run.run_id)

    code, answer = run.command("cancel", run.run_id, "--channel", "terminal", "--proof", proof)

    assert state["waits_again"], "the run never read as running to the cancel"
    assert (code, answer["reason"]["code"]) == (2, "run_not_cancellable"), answer
    text = answer["reason"]["text"]
    assert "running" in text and "waiting_human" not in text, text
    record = run.record()
    assert record.cancel is None and record.status is RunStatus.WAITING_HUMAN
    assert record.last_status_change.why == "asked: gate_itpo", record.last_status_change
