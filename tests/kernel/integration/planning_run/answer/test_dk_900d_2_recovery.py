"""DK-900d-2: whatever moment a continuation fails or dies, the run can still be continued."""

from __future__ import annotations

import subprocess
import sys

import pytest

from kernel.contracts.enums import RunStatus
from kernel.persistence.base import CancelInfo
from kernel.persistence.fsutil import file_lock
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.answer import _support as ans

pytestmark = pytest.mark.shared_layout_reader


class Killed(BaseException):
    """The process dies here: no handler of the kernel sees it."""


def _continue(run: ans.Waiting):
    return sup.graph().continue_planning_run(run.run_id, install_root=run.project.install)


def _real_worker(run: ans.Waiting) -> int:
    """Run the continuation the submit command would have started, to its end."""
    done = subprocess.run(
        [*run.worker_command(), run.run_id, "--resume", run.interaction_id],
        capture_output=True, check=False, timeout=300)
    return done.returncode


def _answered(run: ans.Waiting, choice: str = "approve") -> None:
    """Record the answer; the process that should continue the run does nothing."""
    run.accepted({"choice_id": choice}, worker=ans.DEAD_WORKER)


def _unsettled(run: ans.Waiting, monkeypatch, error: BaseException) -> None:
    """Continue the answered run, failing where its status is written after the drive."""
    from kernel.graphs import worker
    from kernel.graphs.planning import drive

    def fail(*args: object) -> None:
        raise error

    args = [run.run_id, "--resume", run.interaction_id]
    with monkeypatch.context() as patch:
        patch.setattr(drive, "_settle", fail)
        if isinstance(error, Killed):
            with pytest.raises(Killed):
                worker.main(args, install_root=run.project.install)
        else:
            assert worker.main(args, install_root=run.project.install) == 1


@pytest.mark.parametrize(("error", "left"), [
    (OSError("run.json cannot be written"), "failed"), (Killed(), "running"),
], ids=["failed", "killed"])
def test_a_run_that_reached_the_next_gate_unsettled_waits_there_after_continue(
        error, left, waiting, monkeypatch):
    # covers: DK-900d-2
    # angle: failure
    run = waiting("mockdata")
    _answered(run)
    _unsettled(run, monkeypatch, error)
    assert run.record().status.value == left
    roles = run.project.roles()
    graph = sup.graph()
    with file_lock(run.run_dir() / "drive.lock"), pytest.raises(graph.PlanningRefused):
        _continue(run)  # somebody drives it
    assert run.record().status.value == left

    outcome = _continue(run)

    assert (outcome.status, outcome.gate.gate_id) == ("waiting_human", "gate_po")
    assert run.record().status.value == "waiting_human" and run.project.roles() == roles
    run.accepted({"choice_id": "approve"}, interaction_id=outcome.gate.interaction_id,
                 worker=ans.DEAD_WORKER)


def test_a_run_whose_graph_ended_unsettled_is_settled_by_continue(waiting, monkeypatch):
    # covers: DK-900d-2
    # angle: failure
    run = waiting("mockdata")
    _answered(run, "cancel")
    _unsettled(run, monkeypatch, OSError("run.json cannot be written"))
    assert run.record().status.value == "failed"

    outcome = _continue(run)

    assert outcome.status == run.record().status.value == "cancelled"


def test_a_worker_that_finds_the_run_held_does_not_record_a_failure(waiting):
    # covers: DK-900d-2
    # angle: discrimination
    run = waiting("mockdata")
    _answered(run)

    with file_lock(run.run_dir() / "drive.lock"):
        assert _real_worker(run) == 1

    assert (run.record().status.value, run.record().failure) == ("running", None)
    assert _continue(run).gate.gate_id == "gate_po"


def test_resume_refuses_an_answer_to_another_question(waiting):
    # covers: DK-900d-2
    # angle: discrimination
    run = waiting("mockdata")
    _answered(run)
    from kernel.graphs.planning.answer import resume

    store = run.project.store()
    handed = store.get_submission(
        run.run_id, run.interaction_id).submission.model_dump(mode="json")
    steps = run.node_ids()

    with pytest.raises(ValueError, match="int-00000000000000ff"):
        resume(run.run_id, {**handed, "interaction_id": "int-00000000000000ff"},
               install_root=run.project.install)

    assert run.node_ids() == steps and run.project.commits() == []


def _crash_before_status(run: ans.Waiting, monkeypatch, asked: str | None = None) -> None:
    """Die after the answer is in the ledger and before the run is set running."""
    from kernel.graphs.answering import operations

    def die(*args: object) -> None:
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr(operations, "_change", die)
        with pytest.raises(Killed):
            run.submit({"choice_id": "approve"}, interaction_id=asked)
    assert run.ledger(asked).is_file() and run.record().status.value == "waiting_human"


def test_continue_applies_an_answer_the_run_still_waits_on(waiting, monkeypatch):
    # covers: DK-900d-2
    # angle: failure
    run = waiting("mockdata")
    _crash_before_status(run, monkeypatch)

    assert _continue(run).gate.gate_id == "gate_po"


def test_the_same_answer_again_starts_a_run_that_still_waits_on_it(waiting, monkeypatch):
    # covers: DK-900d-2
    # covers: DK-900f-1
    # angle: failure
    run = waiting("mockdata")
    _crash_before_status(run, monkeypatch)

    again = run.accepted({"choice_id": "approve"})

    assert again["replayed"] and run.settled() == "waiting_human", run.record().failure
    assert run.node_ids()[-1] == "open_gate_po"
    calls = len(run.worker_calls())

    run.accepted({"choice_id": "approve"})  # the run is at the next gate now

    assert run.record().status.value == "waiting_human" and len(run.worker_calls()) == calls


def test_an_earlier_answer_again_does_not_start_a_run_stuck_on_a_later_one(
        waiting, monkeypatch):
    # covers: DK-900d-2
    # angle: discrimination
    from kernel.graphs import run_facts
    from kernel.graphs.answering.waiting import open_questions

    run = waiting("mockdata")
    run.accepted({"choice_id": "approve"})
    assert run.settled() == "waiting_human", run.record().failure
    (later,) = open_questions(run_facts.load(run.project.store(), run.run_id))
    _crash_before_status(run, monkeypatch, later.id)
    calls = len(run.worker_calls())

    again = run.accepted({"choice_id": "approve"})  # the answer of the first gate

    assert again["replayed"] and run.record().status.value == "waiting_human", run.record()
    assert len(run.worker_calls()) == calls
    run.accepted({"choice_id": "approve"}, interaction_id=later.id)
    assert run.settled() == "waiting_human", run.record().failure
    assert run.node_ids()[-1] == "open_gate_ba"


def test_the_same_answer_while_the_run_is_being_driven_starts_nothing(waiting, monkeypatch):
    # covers: DK-900d-2
    # angle: discrimination
    from kernel.graphs import worker

    run = waiting("mockdata")
    real, started = worker.start_continuation, []

    def counted(*args, **kwargs):
        started.append(args[2])
        return real(*args, **kwargs)

    monkeypatch.setattr(worker, "start_continuation", counted)
    run.accepted({"choice_id": "approve"})
    assert run.record().status.value == "running"

    again = run.accepted({"choice_id": "approve"})

    assert again["replayed"] and started == [run.interaction_id]
    assert run.settled() == "waiting_human", run.record().failure


def test_continue_refuses_a_cancelled_run_with_a_recorded_answer(waiting):
    # covers: DK-900d-2
    # angle: failure
    run = waiting("mockdata")
    _answered(run)
    store, record = run.project.store(), run.record()
    cancel = CancelInfo(by="human:someone", at=record.updated_at, channel="terminal")
    store.update_run(record.model_copy(
        update={"cancel": cancel, "status": RunStatus.RUNNING}))
    graph = sup.graph()

    with pytest.raises(graph.PlanningRefused):
        _continue(run)

    assert run.project.commits() == []


def test_a_continuation_that_cannot_be_started_leaves_the_run_restartable(waiting):
    # covers: DK-900d-2
    # angle: failure
    run = waiting("mockdata")

    code, answer = run.submit(
        {"choice_id": "approve"}, worker=[sys.executable + "-is-not-there"])

    assert (code, answer["reason"]["code"]) == (2, "worker_start_failed"), answer
    assert run.record().failure.restartable
    assert _continue(run).gate.gate_id == "gate_po"
