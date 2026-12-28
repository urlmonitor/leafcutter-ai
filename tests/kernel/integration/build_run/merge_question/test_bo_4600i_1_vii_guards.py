"""BO-4600i-1-vii: each guard before the one merge holds on its own."""

from __future__ import annotations

import subprocess
from typing import Any

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.answer import _support as ans
from tests.kernel.integration.build_run.merge_question import _step as step
from tests.kernel.integration.build_run.merge_question import _support as mq
from tests.kernel.integration.build_run.merge_question.test_bo_4600i_1_vii_answers import (
    _admit_without_a_person_channel,
)
from tests.kernel.integration.pr_watch import _support as pw

pytestmark = [pytest.mark.shared_layout_reader, mq.LINUX_ONLY]

MERGE = {"choice_id": "merge"}


class Killed(BaseException):
    """The process ends here; no `except Exception` can swallow it."""


def _state(run: mq.MergeRun) -> dict:
    return dict(sup.graph().read_build_state(run.run_id, install_root=run.project.install))


def _assert_merged_once(run: mq.MergeRun) -> None:
    assert run.record().status.value == "completed", run.record().failure
    assert len(run.merge_calls()) == 1 and len(run.merges()) == 1, run.merge_calls()
    assert _state(run)["merged"] is True


@pytest.mark.parametrize("action", ["cancel", "retry", "merge "])
def test_a_library_decision_at_the_merge_question_records_nothing_and_it_stays_answerable(
    action, started,
):
    # covers: BO-4600i-1-vii
    # angle: discrimination
    run = started()
    gate = run.ask()
    from kernel.graphs.build_run.request import DecisionRefused

    with pytest.raises(DecisionRefused):
        sup.graph().resume_build_run(
            run.run_id, {"gate_id": gate.gate_id, "action": action},
            install_root=run.project.install)

    assert not run.ledger().exists(), "an answer was recorded"
    assert run.record().status.value == "waiting_human", run.why()
    run.assert_nothing_merged()
    run.decide("merge")
    _assert_merged_once(run)


@pytest.mark.parametrize("entry", ["no-entry", "library-entry"])
def test_the_merge_step_of_the_graph_asks_the_ledger_for_a_person_itself(entry, started):
    # covers: BO-4600i-1-vii
    # angle: discrimination
    run = started()
    gate = run.ask()
    if entry == "library-entry":
        _admit_without_a_person_channel(run, gate)
    from kernel.graphs.build_run import api
    from kernel.graphs.build_run.merge_question.merge import merge_pull_request

    env = api.run_env(run.project.install, run.run_id)

    done = merge_pull_request(env, {**_state(run), "merge_answer": "merge"})

    run.assert_nothing_merged()
    assert not done.get("merged") and done.get("merge_again") is True, done


def test_an_answer_to_the_first_question_does_not_count_for_the_second(started):
    # covers: BO-4600i-1-vii
    # angle: discrimination
    run = started()
    first = run.ask().interaction_id
    run.show_checks(len(run.required), failed=("lint",))
    run.decide("merge")
    (second,) = run.listed()
    assert second["interaction_id"] != first
    run.show_checks(len(run.required))

    run.submit(MERGE, channel="atlas", interaction_id=first)
    run.settled()
    try:
        run.carry_on()
    except ValueError:
        pass  # refusing and staying as it is are both right

    run.assert_nothing_merged()
    assert run.record().status.value == "waiting_human", run.why()
    assert [item["interaction_id"] for item in run.listed()] == [second["interaction_id"]]
    run.decide("merge")
    _assert_merged_once(run)


@pytest.mark.parametrize("point", ["before_the_call", "after_the_call"])
def test_a_process_that_dies_in_the_merge_step_merges_once_and_ends_with_the_truth(
    point, started,
):
    # covers: BO-4600i-1-vii
    # angle: failure
    run = started()
    run.ask()
    run.accepted(MERGE, channel="atlas", worker=ans.DEAD_WORKER)
    from kernel.graphs.build_run import scripts

    real = scripts.call
    died: list[str] = []

    def dying(env: Any, node: str, script: Any, *rest: Any, **options: Any) -> Any:
        if script != scripts.MERGE:
            return real(env, node, script, *rest, **options)
        if point == "after_the_call":
            real(env, node, script, *rest, **options)
        died.append(node)
        raise Killed

    with pytest.MonkeyPatch.context() as dies:
        dies.setattr(scripts, "call", dying)
        with pytest.raises(Killed):
            run.carry_on()
    assert died and len(run.merges()) == (point == "after_the_call"), run.merges()

    run.carry_on()

    _assert_merged_once(run)
    assert "nothing was merged" not in run.why().lower(), run.why()


def test_two_processes_carrying_out_one_answer_merge_once_and_end_with_the_truth(started):
    # covers: BO-4600i-1-vii
    # angle: boundary
    run = started()
    run.ask()
    run.accepted(MERGE, channel="atlas", worker=ans.DEAD_WORKER)
    line = [*run.worker_command(), run.run_id, "--resume", run.interaction_id]

    both = [subprocess.Popen(line, cwd=run.project.workspace.parent, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
    try:
        for process in both:
            process.communicate(timeout=240)
    finally:
        for process in both:
            process.kill()

    run.settled()
    _assert_merged_once(run)


def test_a_continue_beside_the_worker_in_the_merge_step_is_refused_and_merges_nothing(started):
    # covers: BO-4600i-1-vii
    # angle: boundary
    run = started()
    run.ask()
    held, release = step.hold_first_call(run)
    run.accepted(MERGE, channel="atlas")
    from kernel.graphs.build_run.request import BuildRefused

    try:
        pw.until(held.exists, "the worker to be inside the merge step")
        # A library continue takes no process.lock; only drive.lock stands in its way.
        with pytest.raises(BuildRefused, match="driven by another process"):
            run.carry_on()
        assert run.merge_calls() == [] and run.merges() == [], run.merge_calls()
    finally:
        release.write_text("go", encoding="utf-8")

    run.settled()
    _assert_merged_once(run)
