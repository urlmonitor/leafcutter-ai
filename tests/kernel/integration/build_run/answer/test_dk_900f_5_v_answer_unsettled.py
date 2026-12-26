"""DK-900f-5-v: a continuation that dies just after the next gate, or after its last step."""

from __future__ import annotations

import pytest

from tests.kernel.integration.build_run.answer import _support as ans

pytestmark = pytest.mark.shared_layout_reader


class Killed(BaseException):
    """The process dies here: no handler of the kernel sees it."""


ERRORS = [OSError("run.json cannot be written"), Killed()]
IDS = ["failed", "killed"]


def _die_in(run: ans.Waiting, module_name: str, name: str, error: BaseException,
            when=lambda args: True) -> None:
    """Record the answer, then continue the run here and die in one named function."""
    import importlib

    from kernel.graphs import worker

    module = importlib.import_module(module_name)
    real = getattr(module, name)

    def die(*args, **kwargs):
        if when(args):
            raise error
        return real(*args, **kwargs)

    args = [run.run_id, "--resume", run.interaction_id]
    with run.monkeypatch.context() as patch:
        patch.setattr(module, name, die)
        if isinstance(error, Killed):
            with pytest.raises(Killed):
                worker.main(args, install_root=run.project.install)
        else:
            assert worker.main(args, install_root=run.project.install) == 1


def _answered(run: ans.Waiting, choice: str) -> None:
    run.accepted({"choice_id": choice}, worker=ans.DEAD_WORKER)


@pytest.mark.parametrize("error", ERRORS, ids=IDS)
def test_dying_after_the_next_gate_is_reached_leaves_that_gate_answerable(error, waiting):
    # covers: DK-900f-5-v
    # angle: failure
    run = waiting(ans.RED)
    _answered(run, "retry")
    _die_in(run, "kernel.graphs.build_run.drive", "_settle", error)
    assert run.record().status.value == "waiting_human", run.record().failure
    later = run.question()

    run.accepted({"choice_id": "redraft"}, interaction_id=later)

    assert run.settled() == "waiting_host", run.record().failure
    run.assert_delivered_once()
    assert run.project.calls == [], "the retry called no model here"


def test_dying_while_the_next_gate_is_being_asked_does_not_strand_the_run(waiting):
    # covers: DK-900f-5-v
    # angle: boundary
    """Dies after the record says "waiting" and before the checkpoint waits at the question."""
    run = waiting(ans.RED)
    _answered(run, "retry")
    _die_in(run, "kernel.graphs.runtime", "record_step", Killed(),
            when=lambda args: args[2] == "open_gate_red_gate")
    later = run.question()

    code, _ = run.submit({"choice_id": "redraft"}, interaction_id=later,
                         worker=ans.DEAD_WORKER)
    if code != 0:  # the run may first need to be continued to its gate
        outcome = run.carry_on()
        assert outcome.status == "waiting_human", run.record().failure
        later = outcome.gate.interaction_id
        run.accepted({"choice_id": "redraft"}, interaction_id=later, worker=ans.DEAD_WORKER)

    assert run.carry_on().status == "waiting_host", run.record().failure
    run.assert_delivered_once()


@pytest.mark.parametrize("error", ERRORS, ids=IDS)
def test_dying_after_the_last_step_repeats_nothing(error, waiting):
    # covers: DK-900f-5-v
    # angle: failure
    run = waiting(ans.RED)
    _answered(run, "redraft")
    _die_in(run, "kernel.graphs.build_run.drive", "_settle", error)
    roles = [c["role"] for c in run.project.calls]
    assert len(roles) == 4, roles

    outcome = run.carry_on()

    assert outcome.status == "waiting_host", run.record().failure
    run.assert_delivered_once()
    assert [c["role"] for c in run.project.calls] == roles


@pytest.mark.parametrize("error", ERRORS, ids=IDS)
def test_dying_after_a_cancel_was_carried_out_still_ends_the_run_cancelled(error, waiting):
    # covers: DK-900f-5-v
    # angle: failure
    run = waiting(ans.RED)
    _answered(run, "cancel")
    _die_in(run, "kernel.graphs.build_run.drive", "_settle", error)

    outcome = run.carry_on()

    assert outcome.status == "cancelled", run.record().failure
    run.assert_cancelled_and_taken_back()
    assert run.node_ids().count("cancel_run") == 1
