"""DK-900f-5-v: a run whose process died after the answer was recorded still carries it out."""

from __future__ import annotations

import subprocess
import sys

import pytest

from kernel.contracts.enums import RunStatus
from kernel.persistence.base import CancelInfo
from kernel.persistence.fsutil import file_lock
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.answer import _support as ans

pytestmark = pytest.mark.shared_layout_reader


class Killed(BaseException):
    """The process dies here: no handler of the kernel sees it."""


def _answered(run: ans.Waiting, choice: str = "redraft") -> bytes:
    """Record the answer; the process that should continue the run does nothing."""
    run.accepted({"choice_id": choice}, worker=ans.DEAD_WORKER)
    return run.ledger().read_bytes()


def _real_worker(run: ans.Waiting) -> int:
    done = subprocess.run(
        [*run.worker_command(), run.run_id, "--resume", run.interaction_id],
        capture_output=True, check=False, timeout=600)
    return done.returncode


def _carried_out(run: ans.Waiting, recorded: bytes) -> None:
    """Continue in this process and require the redraft done once, from the recorded answer."""
    outcome = run.carry_on()

    assert outcome.status == "waiting_host", run.record().failure
    run.assert_delivered_once()
    assert [c["role"] for c in run.project.calls] == [
        "test-writer", "python-coder", "pr-reviewer", "test-breaker"]
    assert run.ledger().read_bytes() == recorded


def test_continue_applies_the_answer_recorded_before_the_process_died(waiting):
    # covers: DK-900f-5-v
    # angle: failure
    run = waiting(ans.RED)
    recorded = _answered(run)
    assert run.record().status.value == "running"

    _carried_out(run, recorded)

    code, other = run.submit({"choice_id": "cancel"}, channel="atlas")
    assert code == 2 and "already answered" in other["reason"]["text"], other
    assert other["reason"]["channel"] == "terminal", other


def _die_before_the_status(run: ans.Waiting) -> None:
    from kernel.graphs.answering import operations

    def die(*args: object) -> None:
        raise Killed

    with run.monkeypatch.context() as patch:
        patch.setattr(operations, "_change", die)
        with pytest.raises(Killed):
            run.submit({"choice_id": "redraft"})
    assert run.ledger().is_file() and run.record().status.value == "waiting_human"


def test_continue_applies_an_answer_the_run_still_says_it_waits_on(waiting):
    # covers: DK-900f-5-v
    # angle: failure
    run = waiting(ans.RED)
    _die_before_the_status(run)

    _carried_out(run, run.ledger().read_bytes())


def test_the_same_answer_again_starts_a_run_that_still_waits_on_it(waiting):
    # covers: DK-900f-5-v
    # angle: failure
    run = waiting(ans.RED)
    _die_before_the_status(run)

    again = run.accepted({"choice_id": "redraft"})

    assert again["replayed"] and run.settled() == "waiting_host", run.record().failure
    run.assert_delivered_once()


def test_a_continuation_that_fails_stays_restartable_with_the_recorded_answer(waiting):
    # covers: DK-900f-5-v
    # angle: failure
    """The checkpoint cannot be read when the continuation starts."""
    run = waiting(ans.RED)
    recorded = _answered(run)
    checkpoint = run.run_dir() / "checkpoints.sqlite"
    intact = checkpoint.read_bytes()
    checkpoint.write_bytes(b"not a database, " * 64)
    code = _real_worker(run)
    checkpoint.write_bytes(intact)
    assert (code, run.record().status.value) == (1, "failed")
    assert run.record().failure.restartable, run.record().failure

    _carried_out(run, recorded)


def test_a_continuation_that_cannot_be_started_leaves_the_run_restartable(waiting):
    # covers: DK-900f-5-v
    # angle: failure
    run = waiting(ans.RED)

    code, answer = run.submit(
        {"choice_id": "redraft"}, worker=[sys.executable + "-is-not-there"])

    assert (code, answer["reason"]["code"]) == (2, "worker_start_failed"), answer
    assert run.record().failure.restartable, run.record().failure
    _carried_out(run, run.ledger().read_bytes())


def test_a_run_another_process_drives_is_left_to_it_and_keeps_the_answer(waiting):
    # covers: DK-900f-5-v
    # angle: discrimination
    run = waiting(ans.RED)
    recorded = _answered(run)
    from kernel.graphs.build_run.answer import resume

    handed = run.project.store().get_submission(
        run.run_id, run.interaction_id).submission.model_dump(mode="json")
    steps = run.node_ids()
    with file_lock(run.run_dir() / "drive.lock"):
        with pytest.raises(ValueError):
            resume(run.run_id, handed, install_root=run.project.install)
        assert _real_worker(run) == 1
        with pytest.raises(sup.graph().BuildRefused):
            run.carry_on()
    assert (run.record().status.value, run.record().failure) == ("running", None)
    assert run.node_ids() == steps and run.project.calls == [] and run.worker_calls() == []

    _carried_out(run, recorded)


def test_resume_refuses_an_answer_to_another_question_and_writes_no_ledger(waiting):
    # covers: DK-900f-5-iii
    # angle: discrimination
    run = waiting(ans.RED)
    recorded = _answered(run)
    from kernel.graphs.build_run.answer import resume

    handed = run.project.store().get_submission(
        run.run_id, run.interaction_id).submission.model_dump(mode="json")
    steps = run.node_ids()
    with pytest.raises(ValueError, match="int-00000000000000ff"):
        resume(run.run_id, {**handed, "interaction_id": "int-00000000000000ff"},
               install_root=run.project.install)
    assert run.node_ids() == steps and run.project.calls == []

    resume(run.run_id, handed, install_root=run.project.install)

    run.assert_delivered_once()
    assert run.ledger().read_bytes() == recorded


def test_continue_refuses_a_cancelled_run_with_a_recorded_answer(waiting):
    # covers: DK-900f-1-iv
    # angle: failure
    run = waiting(ans.RED)
    _answered(run)
    store, record = run.project.store(), run.record()
    cancel = CancelInfo(by="human:someone", at=record.updated_at, channel="terminal")
    store.update_run(record.model_copy(
        update={"cancel": cancel, "status": RunStatus.RUNNING}))
    steps = run.node_ids()

    with pytest.raises(sup.graph().BuildRefused):
        run.carry_on()

    assert run.node_ids() == steps and run.project.calls == []
    run.assert_nothing_delivered()
