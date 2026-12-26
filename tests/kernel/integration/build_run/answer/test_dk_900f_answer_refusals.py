"""DK-900f-1 / DK-900f-5: what a build run refuses before anything is recorded."""

from __future__ import annotations

import pytest

from kernel.contracts import Choice, HumanQuestion
from kernel.contracts.enums import RunStatus
from tests.kernel.integration.build_run.answer import _support as ans
from tests.kernel.integration.run_answer._support import Person

pytestmark = pytest.mark.shared_layout_reader


def test_a_choice_the_gate_does_not_offer_is_refused_and_the_next_answer_is_the_first(waiting):
    # covers: DK-900f-5-iv
    # angle: failure
    run = waiting(ans.RED)
    steps = run.node_ids()

    code, answer = run.submit({"choice_id": "approve"})

    assert code == 2 and answer["reason"]["code"] == "semantic_invalid", answer
    assert sorted(answer["reason"]["offered_choices"]) == ["cancel", "redraft", "retry"], answer
    run.assert_nothing_recorded(steps)
    assert not run.accepted({"choice_id": "cancel"})["replayed"]
    assert run.settled() == "cancelled", run.record().failure


@pytest.mark.parametrize("response", [
    {"choice_id": "approve"}, {"choice_id": "accept_partial"}, {"free_text": "redraft it"}, {},
], ids=["another-routes-choice", "unoffered-choice", "text-without-choice", "empty"])
def test_the_route_check_refuses_a_response_without_an_offered_choice(response, waiting):
    # covers: DK-900f-5-iv
    # angle: failure
    """The route's own check, whatever the submission core already refuses."""
    run = waiting(ans.RED)
    from kernel.graphs.build_run.answer import check

    steps = run.node_ids()
    with pytest.raises(ValueError) as refused:
        check(run.run_id, dict(response), install_root=run.project.install)

    assert all(word in str(refused.value) for word in ("retry", "redraft", "cancel"))
    check(run.run_id, {"choice_id": "redraft"}, install_root=run.project.install)
    run.assert_nothing_recorded(steps)


def test_an_agents_answer_is_refused_as_unproven_and_the_persons_answer_then_goes_on(waiting):
    # covers: DK-900f-1-i
    # covers: DK-900f-5-ii
    # angle: failure
    run = waiting(ans.RED)
    steps = run.node_ids()
    run.monkeypatch.setenv("CLAUDECODE", "1")

    code, answer = run.command(
        "submit", run.run_id, run.interaction_id, "0", stdin='{"choice_id": "redraft"}')
    typed_code, typed = run.command("answer", console=Person(run.run_id, "redraft"))

    assert code == 2 and answer["reason"]["code"] == "channel_unverified", answer
    assert typed_code == 2 and typed["reason"]["code"] == "agent_session", typed
    run.assert_nothing_recorded(steps)
    run.monkeypatch.delenv("CLAUDECODE")
    run.type_at_terminal("redraft")
    assert run.settled() == "waiting_host", run.record().failure
    run.assert_delivered_once()


def test_a_question_the_checkpoint_does_not_wait_at_is_not_recorded(waiting):
    # covers: DK-900f-5-iii
    # angle: discrimination
    """The record says the run waits for a person, but its checkpoint waits for the merge."""
    run = waiting(ans.RED)
    run.accepted({"choice_id": "redraft"})
    assert run.settled() == "waiting_host", run.record().failure
    store, stray = run.project.store(), "int-00000000000000ff"
    store.save_interaction(run.run_id, HumanQuestion(
        id=stray, work_item_id="work-00000000000000ff", question="An old question?",
        choices=[Choice(id=c, label=c, consequences="c") for c in ("redraft", "cancel")],
        free_text_allowed=False, state_revision=0))
    store.update_run(run.record().model_copy(
        update={"status": RunStatus.WAITING_HUMAN, "failure": None}))
    calls = len(run.worker_calls())

    code, answer = run.submit({"choice_id": "redraft"}, interaction_id=stray)

    assert code == 2 and answer["reason"]["code"] == "answer_refused", answer
    assert not run.ledger(stray).exists() and len(run.worker_calls()) == calls


def test_the_cancel_command_ends_a_waiting_build_run_and_closes_its_question(waiting):
    # covers: DK-900f-1-iv
    # angle: criterion
    run = waiting(ans.RED)
    steps = run.node_ids()

    person = Person(run.run_id, ":cancel", "y")
    code, answer = run.command("answer", console=person)

    assert code == 0 and run.record().status.value == "cancelled", (answer, person.shown)
    later_code, later = run.submit({"choice_id": "redraft"})
    assert later_code == 2, later
    assert not run.ledger().exists() and run.node_ids() == steps
    assert run.worker_calls() == []
