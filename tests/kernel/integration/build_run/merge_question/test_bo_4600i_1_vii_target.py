"""BO-4600i-1-vii: the approved target branch is the only one merged into, and never by a queue."""

from __future__ import annotations

import json

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.merge_question import _step as step
from tests.kernel.integration.build_run.merge_question import _support as mq

pytestmark = [pytest.mark.shared_layout_reader, mq.LINUX_ONLY]


def _state(run: mq.MergeRun) -> dict:
    return sup.graph().read_build_state(run.run_id, install_root=run.project.install)


def _asked_again(run: mq.MergeRun, gate: str) -> str:
    """The run asks a new question and nothing was merged; return its text."""
    assert run.merges() == [] and run.merge_calls() == [], run.merge_calls()
    assert run.record().status.value == "waiting_human", run.why()
    (asked,) = run.listed()
    assert asked["interaction_id"] != gate, asked
    return asked["question"]


def test_the_question_names_the_target_branch_and_that_branch_is_merged_into(started):
    # covers: BO-4600i-1-vii
    # angle: real_artifact
    run = started()
    run.github.retarget(mq.NUMBER, "production")
    run.ask()
    seen, main = run.github.pull(mq.NUMBER)["head"], run.main_head()

    (asked,) = run.listed()
    assert "production" in asked["question"], asked["question"]
    facts = _state(run)["merge_facts"]
    assert (facts["base"], facts["head"]) == ("production", seen), facts

    assert run.decide("merge") == "completed", run.record().failure
    assert run.branch_head("production") == seen and run.main_head() == main


def test_a_target_changed_after_the_question_merges_nothing_and_asks_again_naming_both(started):
    # covers: BO-4600i-1-vii
    # angle: discrimination
    run = started()
    gate = run.ask()
    main = run.main_head()
    run.github.retarget(mq.NUMBER, "production")

    run.decide("merge")

    text = _asked_again(run, gate.interaction_id)
    assert "main" in text and "production" in text, text
    assert run.main_head() == main and run.branch_head("production") == main


@pytest.mark.parametrize("target,code", [
    ("production", "policy_base_changed"), ("", "step_state_unreadable"),
], ids=["changed", "unreadable"])
def test_the_merge_step_compares_the_approved_target_itself_right_before_merging(
    target, code, started,
):
    # covers: BO-4600i-1-vii
    # angle: failure
    run = started()
    gate = run.ask()
    log = step.observe(run, pull={"base": target})

    run.decide("merge")

    (call,) = step.calls(log)
    assert call["argv"][call["argv"].index("--base") + 1] == "main", call["argv"]
    answer = json.loads(call["stdout"])
    assert (answer["reason_code"], answer["merge_called"]) == (code, False), answer
    _asked_again(run, gate.interaction_id)


def test_a_target_that_cannot_be_read_after_the_question_means_no_merge(started):
    # covers: BO-4600i-1-vii
    # angle: failure
    run = started()
    gate = run.ask()
    run.github.retarget(mq.NUMBER, "")

    run.decide("merge")

    _asked_again(run, gate.interaction_id)


@pytest.mark.parametrize("queue", [{"queue": "enabled"}, {"queued": [mq.NUMBER]}],
                         ids=["the-branch-has-a-queue", "already-in-a-queue"])
def test_with_a_merge_queue_the_merge_is_not_called_and_the_person_is_sent_to_github(
    queue, started,
):
    # covers: BO-4600i-1-vii
    # angle: failure
    run = started()
    gate = run.ask()
    log = step.observe(run, github=queue)

    run.decide("merge")

    answer = json.loads(step.calls(log)[0]["stdout"])
    assert (answer["reason_code"], answer["merge_called"]) == ("policy_merge_queue", False), answer
    text = _asked_again(run, gate.interaction_id).lower()
    assert "merge queue" in text and "on github" in text, text
    assert run.github.read().get("queued", []) == queue.get("queued", []), "it was queued"


@pytest.mark.parametrize("fault", ["forbidden", "garbled", "null", "empty", "missing"])
def test_a_merge_queue_that_cannot_be_read_means_no_merge(fault, started):
    # covers: BO-4600i-1-vii
    # angle: boundary
    run = started()
    gate = run.ask()
    log = step.observe(run, github={"faults": {"graphql": fault}})

    run.decide("merge")

    answer = json.loads(step.calls(log)[0]["stdout"])
    assert (answer["reason_code"], answer["merge_called"]) == (
        "step_merge_queue_unreadable", False), answer
    assert "queue" in _asked_again(run, gate.interaction_id).lower()


def test_without_a_queue_the_step_asks_then_merges_without_auto_or_admin(started):
    # covers: BO-4600i-1-vii
    # angle: seam
    run = started()
    run.ask()
    log = step.observe(run)
    before = len(run.github.calls())

    assert run.decide("merge") == "completed", run.record().failure

    assert json.loads(step.calls(log)[0]["stdout"])["merge_called"] is True
    calls = run.github.calls()[before:]
    asked = [index for index, call in enumerate(calls) if "graphql" in call]
    merged = [index for index, call in enumerate(calls) if call[:2] == ["pr", "merge"]]
    assert len(asked) == len(merged) == 1 and asked[0] < merged[0], calls
    assert "--match-head-commit" in calls[merged[0]], calls[merged[0]]
    assert not {"--auto", "--admin"} & set(calls[merged[0]]), calls[merged[0]]
