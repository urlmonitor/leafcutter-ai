"""BO-4600i-1-vii: a merge that was called and not confirmed is unknown, never "not merged"."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.answer import _support as ans
from tests.kernel.integration.build_run.merge_question import _support as mq

pytestmark = [pytest.mark.shared_layout_reader, mq.LINUX_ONLY]

CLAIM = r"nothing (was |has been |is |got )?merged|not been merged|(was|is) not merged"
UNKNOWN = r"unknown|not (been )?confirmed|not confirmed|could not be confirmed"
UNREADABLE = r"cannot be read|unreadable|could not be read"


def _state(run: mq.MergeRun) -> dict:
    return sup.graph().read_build_state(run.run_id, install_root=run.project.install)


def _said(run: mq.MergeRun) -> str:
    """What the run says and records now: status, failure, open question, merge steps."""
    record = run.record()
    said = [record.last_status_change.why if record.last_status_change else "",
            record.failure.model_dump_json() if record.failure else "",
            json.dumps([step.output for step in run.steps()
                        if step.node_id == "merge_pull_request"]),
            *(item["question"] for item in run.listed())]
    return "\n".join(said).lower()


def _unconfirmed(started, how: str) -> mq.MergeRun:
    """A run whose one merge call was made and could not be confirmed."""
    run = started()
    run.ask()
    run.github.change(on_merge=how)
    run.decide("merge")
    assert len(run.merge_calls()) == 1, run.merge_calls()
    return run


@pytest.mark.parametrize("how", ["vanish", "vanish_unmerged", "false_success"])
def test_after_an_unconfirmed_merge_call_the_run_asks_and_says_the_outcome_is_unknown(
    how, started,
):
    # covers: BO-4600i-1-vii
    # angle: discrimination
    run = _unconfirmed(started, how)

    assert run.record().status.value == "waiting_human", run.why()
    said = _said(run)
    assert not re.search(CLAIM, said), said
    assert re.search(UNKNOWN, said), said
    state = _state(run)
    assert (state["merged"], state["merge_unknown"]) == (False, True), state


def test_leave_open_with_github_unreadable_after_an_unknown_outcome_asks_again_saying_why(
    started,
):
    # covers: BO-4600i-1-vii
    # angle: failure
    run = _unconfirmed(started, "vanish")
    (before,) = run.listed()

    status = run.decide("leave_open")

    assert status == "waiting_human", (status, run.why())
    (asked,) = run.listed()
    assert asked["interaction_id"] != before["interaction_id"]
    assert re.search(UNREADABLE, asked["question"].lower()), asked["question"]
    assert not re.search(CLAIM, _said(run)), _said(run)
    assert len(run.merge_calls()) == 1


def test_leave_open_after_an_unknown_outcome_completes_as_merged_when_github_says_so(started):
    # covers: BO-4600i-1-vii
    # angle: discrimination
    run = _unconfirmed(started, "vanish")
    run.github.change(unreadable=False)

    status = run.decide("leave_open")

    assert status == "completed", (status, run.why())
    assert _state(run)["merged"] is True and "merged" in run.why(), run.why()
    assert not re.search(CLAIM, run.why().lower()), run.why()
    assert len(run.merges()) == 1 and len(run.merge_calls()) == 1


def test_leave_open_after_an_unknown_outcome_leaves_it_open_when_github_says_open(started):
    # covers: BO-4600i-1-vii
    # angle: criterion
    run = _unconfirmed(started, "vanish_unmerged")
    run.github.change(unreadable=False)

    status = run.decide("leave_open")

    assert status == "completed", (status, run.why())
    assert _state(run)["merged"] is False and re.search(r"\bopen\b", run.why()), run.why()
    assert run.merges() == [] and len(run.merge_calls()) == 1


class Killed(BaseException):
    """The process ends here; no `except Exception` can swallow it."""


def _end_after_the_call(run: mq.MergeRun, ending: Callable[[str], BaseException]) -> None:
    """Answer merge; the merge step runs, and its answer is never taken: `ending` is raised."""
    run.accepted({"choice_id": "merge"}, channel="atlas", worker=ans.DEAD_WORKER)
    from kernel.graphs.build_run import scripts

    real = scripts.call

    def lost(env: Any, node: str, script: Any, *rest: Any, **options: Any) -> Any:
        done = real(env, node, script, *rest, **options)
        if script != scripts.MERGE:
            return done
        raise ending(node)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(scripts, "call", lost)
        run.carry_on()


def _asks_unknown(run: mq.MergeRun) -> None:
    assert run.record().status.value == "waiting_human", (run.why(), run.record().failure)
    said = _said(run)
    assert not re.search(CLAIM, said), said
    (asked,) = run.listed()
    assert re.search(UNKNOWN, asked["question"].lower()), asked["question"]
    state = _state(run)
    assert (state["merged"], state["merge_unknown"]) == (False, True), state
    assert len(run.merge_calls()) == 1, run.merge_calls()


@pytest.mark.parametrize("how,blocked", [("vanish_unmerged", False), ("false_success", True)],
                         ids=["github-unreadable-after", "a-check-red-after"])
def test_a_process_that_dies_after_an_unconfirmed_call_says_unknown_when_carried_on(
    how, blocked, started,
):
    # covers: BO-4600i-1-vii
    # angle: discrimination
    run = started()
    run.ask()
    run.github.change(on_merge=how)
    with pytest.raises(Killed):
        _end_after_the_call(run, lambda _node: Killed())
    assert len(run.merge_calls()) == 1, run.merge_calls()
    if blocked:  # the run carried on makes no second call, so only its own note can tell
        run.show_checks(len(run.required), failed=("lint",))

    run.carry_on()

    _asks_unknown(run)


def test_a_merge_step_that_is_ended_before_it_answers_leaves_the_outcome_unknown(started):
    # covers: BO-4600i-1-vii
    # angle: failure
    run = started()
    run.ask()
    run.github.change(on_merge="false_success")
    from kernel.graphs.build_run.request import StageStop

    _end_after_the_call(run, lambda node: StageStop(
        node, kind="step_answer", code="script_did_not_run", remedy="the step was ended"))

    _asks_unknown(run)


def test_a_later_refusal_without_a_call_keeps_the_earlier_unknown_outcome(started):
    # covers: BO-4600i-1-vii
    # angle: discrimination
    run = _unconfirmed(started, "false_success")
    run.github.change(on_merge=None, queue="enabled")

    run.decide("merge")

    _asks_unknown(run)


def test_a_refusal_without_any_call_says_that_nothing_was_merged(started):
    # covers: BO-4600i-1-vii
    # angle: boundary
    run = started()
    run.ask()
    run.github.change(queue="enabled")

    run.decide("merge")

    (asked,) = run.listed()
    text = asked["question"].lower()
    assert re.search(CLAIM, text) and not re.search(UNKNOWN, text), text
    assert _state(run)["merge_unknown"] is False
    assert not (run.run_dir() / "work" / "merge-called").exists()


def test_a_request_found_closed_after_an_unknown_outcome_ends_the_unknown(started):
    # covers: BO-4600i-1-vii
    # angle: boundary
    run = _unconfirmed(started, "false_success")
    assert (run.run_dir() / "work" / "merge-called").exists()
    run.github.closed_elsewhere(mq.NUMBER)

    assert run.decide("merge") == "waiting_human", run.why()

    (asked,) = run.listed()
    text = asked["question"].lower()
    assert "closed" in text and not re.search(UNKNOWN, text), text
    assert _state(run)["merge_unknown"] is False
    assert not (run.run_dir() / "work" / "merge-called").exists()
    assert len(run.merge_calls()) == 1
