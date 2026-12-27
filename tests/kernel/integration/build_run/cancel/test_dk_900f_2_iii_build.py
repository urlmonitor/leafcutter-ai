"""DK-900f-2-iii: the build route's starts, continuations and late reports after a cancel."""

from __future__ import annotations

import logging

import pytest

from kernel.contracts.base import new_id, utc_now
from kernel.contracts.enums import RunStatus
from kernel.persistence.base import CancelInfo, NodeFailure, RunRecord, StatusChange
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.answer import _support as ans
from tests.kernel.integration.build_run.answer.test_dk_900f_5_v_answer_unsettled import (
    Killed,
    _die_in,
)
from tests.kernel.integration.build_run.cancel._support import cancel_command
from tests.kernel.integration.planning_run.answer import _race

pytestmark = pytest.mark.shared_layout_reader

BOOM = "the coder broke for a reason of its own"


def _cancelled_record() -> RunRecord:
    at = utc_now()
    return RunRecord(
        run_id=sup.RUN_ID, root_task_id=new_id("task"), run_kind="build", name=_answers.AC_ID,
        status=RunStatus.CANCELLED,
        cancel=CancelInfo(by="human:person", at=at, channel="terminal"),
        last_status_change=StatusChange(
            by="person", channel="terminal", at=at, why="the person cancelled the run"))


@pytest.mark.parametrize("case", ["start", "resume", "continue-running", "continue-failed"])
def test_start_resume_and_continue_of_a_cancelled_build_run_call_no_model(
        project, monkeypatch, tmp_path, case):
    # covers: DK-900f-2-iii
    # angle: discrimination
    graph = sup.graph()
    sup.scenario(project, monkeypatch)
    run_dir = project.log_root / "runs" / sup.RUN_ID
    saved: list = []
    if case == "start":
        project.store().create_run(_cancelled_record())
        saved.append(_race.kept(run_dir))
        refusal, fired = graph.BuildRefused, None

        def go() -> object:
            return sup.start(project)
    else:
        assert sup.start(project).status == "waiting_host", project.record().failure
        if case == "resume":
            event = sup.checks(6, merged=True)
            sup.tell_github(project, event)
            refusal = graph.DecisionRefused

            def cancel(*_: object) -> None:
                code, answer = cancel_command(project.install, tmp_path / "config", sup.RUN_ID)
                assert code == 0, answer
                saved.append(_race.kept(run_dir))

            def go() -> object:
                return graph.resume_build_run(sup.RUN_ID, event, install_root=project.install)
        else:
            left = {"status": RunStatus.RUNNING}
            if case == "continue-failed":
                left = {"status": RunStatus.FAILED, "failure": NodeFailure(
                    node="watch_merge", kind="crashed", code="step_crashed", attempt=1,
                    handling="M3", restartable=True, remedy="it died",
                    input_fingerprint="sha256:" + "0" * 64)}
            project.store().update_run(project.record().model_copy(update=left))
            refusal = graph.BuildRefused

            def cancel(*written: object) -> None:
                _race.write_cancel(written[0], str(written[1]))
                saved.append(_race.kept(run_dir))

            def go() -> object:
                return graph.continue_build_run(sup.RUN_ID, install_root=project.install)
        fired = _race.before_running_write(monkeypatch, cancel)
    steps = project.nodes() if fired is not None else []
    calls, delivered = len(project.calls), project.step_calls()
    requirement = (project.workspace / _answers.RECORD_PATH).read_bytes()

    with pytest.raises(refusal) as refused:
        go()

    assert fired is None or fired == [sup.RUN_ID]
    assert "cancel" in str(refused.value).lower(), refused.value
    assert project.nodes() == steps and len(project.calls) == calls
    assert project.step_calls() == delivered
    assert (project.workspace / _answers.RECORD_PATH).read_bytes() == requirement
    assert _race.kept(run_dir) == saved[0] and project.record().status is RunStatus.CANCELLED


@pytest.mark.parametrize("report", ["gate-asks", "step-raises", "step-stops"])
def test_a_build_drive_that_reports_after_the_cancel_ends_cancelled_and_releases_the_claim(
        project, monkeypatch, caplog, report):
    # covers: DK-900f-2-iii
    # angle: failure
    from kernel.graphs import runtime
    from kernel.graphs.build_run.request import StageStop
    from kernel.standalone_agent import graph_node

    sup.scenario(project, monkeypatch, tests="green" if report == "gate-asks" else "red")
    run_dir = project.log_root / "runs" / sup.RUN_ID
    requirement = project.workspace / _answers.RECORD_PATH
    unclaimed = requirement.read_bytes()
    saved: list = []

    def cancel() -> None:
        assert requirement.read_bytes() != unclaimed, "control: the run holds a claim here"
        _race.write_cancel(project.store(), sup.RUN_ID)
        saved.append((_race.kept(run_dir), len(project.calls)))

    real_step, real_call = runtime.record_step, graph_node.run_assignment

    def in_a_step(*args, **kwargs):
        if args[2] != "red_gate" or saved:
            return real_step(*args, **kwargs)
        if report == "gate-asks" and kwargs.get("attempt") != 2:
            return real_step(*args, **kwargs)
        if report == "step-raises":
            return real_step(*args, **kwargs)
        cancel()
        if report == "step-stops":
            raise StageStop("red_gate", kind="check_failed", code="recorded_stop",
                            remedy="a recorded stop")
        return real_step(*args, **kwargs)  # the gate then asks: it writes from inside a node

    def in_implement(assignment, **parameters):
        if report == "step-raises" and assignment["role"] == "python-coder":
            cancel()
            raise RuntimeError(BOOM)
        return real_call(assignment, **parameters)

    monkeypatch.setattr(runtime, "record_step", in_a_step)
    monkeypatch.setattr(graph_node, "run_assignment", in_implement)
    caplog.set_level(logging.INFO)

    outcome = sup.start(project)

    assert saved, "the drive never reached the step"
    assert outcome.status == "cancelled", (outcome.status, project.record().failure)
    assert _race.kept(run_dir) == saved[0][0]
    failure = project.record().failure
    assert failure is None or failure.kind != "crashed", failure
    assert len(project.calls) == saved[0][1], "a model was called after the cancel"
    assert requirement.read_bytes() == unclaimed, "the requirement stays claimed"
    errors = [logging.Formatter().format(r) for r in caplog.records if r.levelno >= logging.ERROR]
    if report == "step-raises":
        assert any("Traceback" in e and f"RuntimeError: {BOOM}" in e for e in errors), errors
    else:
        assert errors == [], "the refused report was logged as a crash"


@pytest.fixture
def waiting(install, tmp_path, monkeypatch):
    """A build run at its red gate, as the answer tests make it."""
    return lambda: ans.waiting_at(install, tmp_path, monkeypatch, ans.RED)


def _record_and_die(run: ans.Waiting, interaction_id: str) -> None:
    """Record an answer and die before the run says running."""
    from kernel.graphs.answering import operations

    def die(*args: object) -> None:
        raise Killed

    with run.monkeypatch.context() as patch:
        patch.setattr(operations, "_change", die)
        with pytest.raises(Killed):
            run.submit({"choice_id": "redraft"}, interaction_id=interaction_id)
    assert run.record().status.value == "waiting_human"


def _cancel_before_running(run: ans.Waiting, *, skip: int = 0) -> list:
    """Cancel by the real command just before a write of running over a waiting run."""
    saved: list = []

    def cancel(*_: object) -> None:
        code, answer = cancel_command(run.project.install, run.config_dir, run.run_id)
        assert code == 0, answer
        saved.extend([_race.kept(run.run_dir()), run.node_ids(), len(run.project.calls)])

    _race.before_running_write(run.monkeypatch, cancel, stored="waiting_human", skip=skip)
    return saved


def _nothing_after(run: ans.Waiting, saved: list) -> None:
    assert saved, "the cancel never landed"
    assert _race.kept(run.run_dir()) == saved[0] and run.record().status.value == "cancelled"
    assert run.node_ids() == saved[1] and len(run.project.calls) == saved[2]
    run.assert_nothing_delivered()


def test_a_cancel_before_continue_applies_a_recorded_answer_refuses_it(waiting):
    # covers: DK-900f-2-iii
    # angle: discrimination
    run = waiting()
    _record_and_die(run, run.interaction_id)
    saved = _cancel_before_running(run)

    with pytest.raises(sup.graph().BuildRefused) as refused:
        run.carry_on()

    assert "cancel" in str(refused.value).lower(), refused.value
    _nothing_after(run, saved)


@pytest.mark.parametrize("route", ["continue", "worker"])
def test_a_cancel_after_a_half_asked_question_is_asked_ends_cancelled(waiting, route):
    # covers: DK-900f-2-iii
    # angle: seam
    """answer.apply() writes running after the question was asked to its end."""
    from kernel.graphs import worker

    run = waiting()
    run.accepted({"choice_id": "retry"}, worker=ans.DEAD_WORKER)
    _die_in(run, "kernel.graphs.runtime", "record_step", Killed(),
            when=lambda args: args[2] == "open_gate_red_gate")
    later = run.question()
    if route == "continue":
        _record_and_die(run, later)
        saved = _cancel_before_running(run, skip=1)  # the first such write is continue's own

        with pytest.raises(sup.graph().BuildRefused) as refused:
            run.carry_on()

        assert "cancel" in str(refused.value).lower(), refused.value
    else:
        run.accepted({"choice_id": "redraft"}, interaction_id=later, worker=ans.DEAD_WORKER)
        saved = _cancel_before_running(run)

        code = worker.main(
            [run.run_id, "--resume", later], install_root=run.project.install)

        assert code == 0
    assert saved, "the cancel never landed"
    assert _race.kept(run.run_dir()) == saved[0] and run.record().status.value == "cancelled"
    failure = run.record().failure
    assert failure is None or failure.kind != "crashed", failure
    assert len(run.project.calls) == saved[2]
    run.assert_nothing_delivered()


def test_a_cancel_after_the_question_was_asked_again_refuses_the_continue(waiting):
    # covers: DK-900f-2-iii
    # angle: seam
    """No answer is recorded for the new question, so nothing later writes running."""
    from kernel.graphs.build_run import api

    run = waiting()
    run.accepted({"choice_id": "retry"}, worker=ans.DEAD_WORKER)
    _die_in(run, "kernel.graphs.runtime", "record_step", Killed(),
            when=lambda args: args[2] == "open_gate_red_gate")
    saved: list = []
    real = api.ask_again

    def asked_then_cancelled(env):
        found = real(env)
        assert run.record().status.value == "waiting_human", "control: it waits again"
        code, answer = cancel_command(run.project.install, run.config_dir, run.run_id)
        assert code == 0, answer
        saved.extend([_race.kept(run.run_dir()), run.node_ids()])
        return found

    run.monkeypatch.setattr(api, "ask_again", asked_then_cancelled)

    with pytest.raises(sup.graph().BuildRefused) as refused:
        run.carry_on()

    assert saved, "the cancel never landed"
    assert "cancel" in str(refused.value).lower(), refused.value
    assert _race.kept(run.run_dir()) == saved[0] and run.node_ids() == saved[1]
    run.assert_nothing_delivered()


@pytest.mark.parametrize("failure", ["refused", "crashed"])
def test_a_start_that_fails_after_the_cancel_ends_cancelled(
        project, monkeypatch, caplog, failure):
    # covers: DK-900f-2-iii
    # angle: failure
    from kernel.graphs.build_run import preflight
    from kernel.graphs.build_run.request import StageStop

    sup.graph()
    sup.scenario(project, monkeypatch)
    run_dir = project.log_root / "runs" / sup.RUN_ID
    saved: list = []

    def cancelled_then_failing(*_: object) -> None:
        _race.write_cancel(project.store(), sup.RUN_ID)
        saved.append(_race.kept(run_dir))
        if failure == "refused":
            raise StageStop("start", kind="check_failed", code="recorded_stop", remedy=BOOM)
        raise RuntimeError(BOOM)

    monkeypatch.setattr(preflight, "check", cancelled_then_failing)
    caplog.set_level(logging.INFO)

    outcome = sup.start(project)

    assert saved, "the start never reached its checks"
    assert outcome.status == "cancelled" and project.record().failure is None
    assert _race.kept(run_dir) == saved[0] and project.calls == []
    errors = [logging.Formatter().format(r) for r in caplog.records if r.levelno >= logging.ERROR]
    assert any("Traceback" in e and BOOM in e for e in errors), errors
