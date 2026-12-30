"""DK-900b-1 / DK-900f-1: the answers of the green gate and the wrong-version gate, carried out."""

from __future__ import annotations

import pytest

from tests.kernel.integration.build_run.answer import _support as ans

pytestmark = pytest.mark.shared_layout_reader

CODE_GATES = [ans.GREEN, ans.WRONG]


@pytest.mark.parametrize("stage", CODE_GATES)
def test_retry_runs_the_gate_again_on_the_same_files_without_a_model_call(stage, waiting):
    # covers: DK-900b-1
    # covers: DK-900f-1
    # angle: criterion
    run = waiting(stage)
    runs = run.node_ids().count(ans.CHECK_NODE[stage])

    run.accepted({"choice_id": "retry"})

    assert run.settled() == "waiting_human", run.record().failure
    assert run.worker_calls() == [], "a retry calls no model"
    assert run.node_ids().count(ans.CHECK_NODE[stage]) == runs + 1
    assert run.question() != run.interaction_id
    run.assert_nothing_delivered()


def test_redraft_at_the_green_gate_has_the_coder_draft_again_and_delivers_once(waiting):
    # covers: DK-900b-1
    # covers: DK-900f-1
    # angle: criterion
    run = waiting(ans.GREEN)

    run.type_at_terminal("redraft")

    assert run.settled() == "waiting_host", run.record().failure
    run.assert_delivered_once()
    assert run.worker_roles() == ["python-coder", "pr-reviewer", "test-breaker"]
    assert "failing_tests" in run.worker_calls()[0]["assignment"]["goal"]
    assert run.node_ids().count("write_failing_tests") == 1
    assert run.node_ids().count("red_gate") == 1


def test_redraft_at_the_wrong_version_gate_redrafts_the_code_and_asks_again(waiting):
    # covers: DK-900b-1
    # covers: DK-900f-1
    # angle: criterion
    """The test still misses the wrong version, so the pinned one survives the new code too."""
    run = waiting(ans.WRONG)

    run.accepted({"choice_id": "redraft"})

    assert run.settled() == "waiting_human", run.record().failure
    assert run.worker_roles() == ["python-coder", "pr-reviewer"], "no second preparer reply"
    assert "survivors" in run.worker_calls()[0]["assignment"]["goal"]
    assert run.question() != run.interaction_id
    # DK-900b-1-vii: the run gave its tests back three times before it asked.
    for node, times in (("write_failing_tests", 4), ("red_gate", 4), ("changelog_entry", 1),
                        ("stage_knowledge", 1)):
        assert run.node_ids().count(node) == times, node
    run.assert_nothing_delivered()


@pytest.mark.parametrize("stage", CODE_GATES)
def test_cancel_at_a_code_gate_takes_the_runs_files_and_claim_back(stage, waiting):
    # covers: DK-900b-1
    # covers: DK-900f-1
    # angle: criterion
    run = waiting(stage)

    run.accepted({"choice_id": "cancel"}, channel="atlas")

    assert run.settled() == "cancelled", run.record().failure
    run.assert_cancelled_and_taken_back()
    assert run.node_ids().count("cancel_run") == 1 and run.worker_calls() == []
    assert run.entry()["channel"] == "atlas"
