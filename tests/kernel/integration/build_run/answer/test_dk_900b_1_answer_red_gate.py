"""DK-900b-1-ii / DK-900f-1: the three answers of the failed red gate, carried out."""

from __future__ import annotations

import os

import pytest

from tests.kernel.integration.build_run.answer import _support as ans
from tests.kernel.integration.run_answer._support import Person

pytestmark = pytest.mark.shared_layout_reader

DELIVERY_ROLES = ["python-coder", "pr-reviewer", "test-breaker"]


def test_redraft_typed_at_leafcutter_answer_continues_the_same_run_to_its_pull_request(waiting):
    # covers: DK-900b-1-ii
    # covers: DK-900f-1
    # angle: reachability
    run = waiting(ans.RED)
    _, listed = run.command("answer", console=Person())
    (asked,) = listed["questions"]
    assert (asked["run_id"], asked["answerable"]) == (run.run_id, True), asked

    run.type_at_terminal("redraft")

    assert run.settled() == "waiting_host", run.record().failure
    run.assert_delivered_once()
    assert run.project.store().list_run_dirs() == [run.run_id]
    assert run.worker_roles() == ["test-writer", *DELIVERY_ROLES]
    assert {call["pid"] for call in run.worker_calls()} != {os.getpid()}
    assert ans.REASON in run.worker_calls()[0]["assignment"]["goal"]
    assert run.node_ids().count("red_gate") == 3 and run.project.calls == []
    assert run.entry()["channel"] == "terminal"
    assert run.entry()["submission"]["response"] == {"choice_id": "redraft"}


def test_retry_checks_the_same_files_without_a_model_call_and_asks_a_new_question(waiting):
    # covers: DK-900b-1-ii
    # covers: DK-900f-1
    # angle: criterion
    run = waiting(ans.RED)

    run.accepted({"choice_id": "retry"}, channel="atlas")

    assert run.settled() == "waiting_human", run.record().failure
    assert run.worker_calls() == [], "a retry calls no model"
    assert run.node_ids().count("red_gate") == 3
    assert run.node_ids().count("write_failing_tests") == 2
    assert run.record().failure.code == ans.REASON
    again = run.question()
    assert again != run.interaction_id
    run.assert_nothing_delivered()

    run.accepted({"choice_id": "redraft"}, interaction_id=again)

    assert run.settled() == "waiting_host", run.record().failure
    run.assert_delivered_once()
    assert run.worker_roles() == ["test-writer", *DELIVERY_ROLES]


def test_cancel_ends_the_run_removes_its_files_and_releases_the_claim(waiting):
    # covers: DK-900b-1-ii
    # covers: DK-900f-1
    # angle: criterion
    run = waiting(ans.RED)
    assert run.project.requirement()["work_status"] == "in_progress"

    run.type_at_terminal("cancel")

    assert run.settled() == "cancelled", run.record().failure
    run.assert_cancelled_and_taken_back()
    assert run.node_ids().count("cancel_run") == 1
    assert run.worker_calls() == [] and run.project.calls == []
    assert run.entry()["submission"]["response"] == {"choice_id": "cancel"}
