"""BO-4600i-1-vii: when the required checks have finished, the run asks, and merges nothing yet."""

from __future__ import annotations

import re

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.merge_question import _support as mq

pytestmark = [pytest.mark.shared_layout_reader, mq.LINUX_ONLY]

GREEN = r"\b(green|passed|successful)\b"
RED = r"\b(red|failed|failing)\b"
NONE_REQUIRED = r"\bno (required )?checks?\b"


@pytest.mark.parametrize("required,failed", [
    (mq.CHECKS, ()), (mq.CHECKS, ("lint",)), ((), ()),
], ids=["all-green", "lint-red", "none-required"])
def test_after_the_checks_finish_the_run_waits_and_asks_to_merge_naming_branch_address_and_checks(
    required, failed, started,
):
    # covers: BO-4600i-1-vii
    # angle: seam
    run = started(required=required)
    if required:
        early = run.tell(4)
        assert (early.status, early.gate) == ("waiting_host", None), early
        assert run.listed() == []

    run.ask(failed=failed)

    assert run.record().status.value == "waiting_human"
    assert run.record().failure is None, "a merge question is no failure"
    (asked,) = run.listed()
    text = asked["question"]
    for part in (mq.QUESTION, "ac/UXP-920a-1", mq.URL):
        assert part in text, (part, text)
    said = text.replace(mq.URL, "").lower()
    if failed:
        assert re.search(RED, said) and "lint" in said, text
    elif required:
        assert re.search(GREEN, said) and not re.search(RED, said), text
    else:
        assert re.search(NONE_REQUIRED, said), text
    run.assert_nothing_merged()


def test_the_merge_question_is_listed_with_exactly_three_answers_and_what_each_leads_to(started):
    # covers: BO-4600i-1-vii
    # angle: criterion
    run = started()
    gate = run.ask()

    (asked,) = run.listed()

    assert asked["answerable"] is True and asked["interaction_id"] == gate.interaction_id, asked
    assert sorted(choice["id"] for choice in asked["choices"]) == mq.CHOICES, asked
    assert sorted(gate.choices) == mq.CHOICES
    said = [(choice["consequences"] or "").strip() for choice in asked["choices"]]
    assert all(said) and len(set(said)) == 3, said


def test_while_the_question_is_open_nothing_is_merged_and_no_model_is_called(started):
    # covers: BO-4600i-1-vii
    # angle: discrimination
    run = started()
    gate = run.ask()
    from kernel.graphs.build_run.request import BuildRefused, DecisionRefused

    main, steps = run.main_head(), run.node_ids()
    models = sup.graph().read_build_state(
        run.run_id, install_root=run.project.install)["model_steps"]

    code, shown = run.command("status", run.run_id)
    assert code == 0, shown
    assert len(run.listed()) == 1
    with pytest.raises(BuildRefused):
        run.carry_on()
    with pytest.raises(DecisionRefused):
        run.tell()
    with pytest.raises(DecisionRefused):
        run.tell(merged=True, pr_number=mq.NUMBER)
    code, refused = run.submit({"choice_id": "request_changes"}, channel="atlas")
    assert code == 2 and "feedback" in refused["reason"]["text"].lower(), refused
    for choice in ("merge", "leave_open"):
        code, refused = run.submit({"choice_id": choice, "free_text": "but later"},
                                   channel="atlas")
        assert code == 2, (choice, refused)

    assert not run.ledger().exists()
    assert run.record().status.value == "waiting_human"
    assert [item["interaction_id"] for item in run.listed()] == [gate.interaction_id]
    run.assert_nothing_merged()
    assert run.main_head() == main
    assert run.project.calls == [] and run.worker_calls() == []
    state = sup.graph().read_build_state(run.run_id, install_root=run.project.install)
    assert state["model_steps"] == models and state["merged"] is False
    assert [node for node in run.node_ids() if node not in steps] == []
