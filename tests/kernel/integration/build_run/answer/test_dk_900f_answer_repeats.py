"""DK-900f-1-iii / DK-900f-5-i: the same or another answer sent again continues nothing twice."""

from __future__ import annotations

import pytest

from tests.kernel.integration.build_run.answer import _support as ans

pytestmark = pytest.mark.shared_layout_reader


def _counted(run: ans.Waiting) -> list[str]:
    """Note every continuation process that is started."""
    from kernel.graphs import worker

    real, started = worker.start_continuation, []

    def counted(*args, **kwargs):
        started.append(args[2])
        return real(*args, **kwargs)

    run.monkeypatch.setattr(worker, "start_continuation", counted)
    return started


def test_the_same_answer_while_the_run_is_driven_and_after_it_starts_nothing_more(waiting):
    # covers: DK-900f-1-iii
    # covers: DK-900f-5-i
    # angle: discrimination
    run = waiting(ans.RED)
    started = _counted(run)
    run.accepted({"choice_id": "redraft"})

    during = run.accepted({"choice_id": "redraft"})
    assert run.settled() == "waiting_host", run.record().failure
    after = run.accepted({"choice_id": "redraft"})
    code, other = run.submit({"choice_id": "cancel"}, channel="atlas")

    assert during["replayed"] and after["replayed"] and started == [run.interaction_id]
    assert code == 2 and "already answered" in other["reason"]["text"], other
    assert other["reason"]["channel"] == "terminal", other
    assert run.entry()["submission"]["response"] == {"choice_id": "redraft"}
    run.assert_delivered_once()
    assert len(run.worker_calls()) == 4


def test_an_earlier_answer_again_does_not_start_a_run_stuck_on_a_later_one(waiting):
    # covers: DK-900f-1-iii
    # angle: discrimination
    run = waiting(ans.RED)
    run.accepted({"choice_id": "retry"})
    assert run.settled() == "waiting_human", run.record().failure
    later = run.question()
    _die_before_the_status(run, later)
    started = _counted(run)

    again = run.accepted({"choice_id": "retry"})

    assert again["replayed"] and started == []
    assert run.record().status.value == "waiting_human" and run.worker_calls() == []
    run.accepted({"choice_id": "redraft"}, interaction_id=later)
    assert run.settled() == "waiting_host", run.record().failure
    run.assert_delivered_once()


class _Killed(BaseException):
    """The process dies here."""


def _die_before_the_status(run: ans.Waiting, asked: str) -> None:
    """Die after the answer is in the ledger and before the run is set running."""
    from kernel.graphs.answering import operations

    def die(*args: object) -> None:
        raise _Killed

    with run.monkeypatch.context() as patch:
        patch.setattr(operations, "_change", die)
        with pytest.raises(_Killed):
            run.submit({"choice_id": "redraft"}, interaction_id=asked)
    assert run.ledger(asked).is_file() and run.record().status.value == "waiting_human"
