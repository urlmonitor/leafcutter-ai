"""BO-4600i-1-vii: the person's answer merges exactly once, or leaves the pull request open."""

from __future__ import annotations

import json
import re

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.merge_question import _support as mq

pytestmark = [pytest.mark.shared_layout_reader, mq.LINUX_ONLY]

MERGE = {"choice_id": "merge"}


def _set_merge_method(run: mq.MergeRun, method: str) -> None:
    path = run.project.install / "config" / "merge_pr_step.json"
    assert path.is_file(), "the install has no config/merge_pr_step.json"
    contract = json.loads(path.read_text(encoding="utf-8"))
    assert contract.get("merge_method") != method, "the test needs a method that is not default"
    path.write_text(json.dumps({**contract, "merge_method": method}), encoding="utf-8")


def _merged(run: mq.MergeRun) -> bool:
    return sup.graph().read_build_state(run.run_id, install_root=run.project.install)["merged"]


def test_merge_merges_exactly_this_pull_request_once_with_the_seen_commit_and_completes(started):
    # covers: BO-4600i-1-vii
    # angle: real_artifact
    run = started()
    run.ask()
    seen = run.github.pull(mq.NUMBER)["head"]
    _set_merge_method(run, "rebase")

    run.accepted(MERGE, channel="atlas")

    assert run.settled() == "completed", run.record().failure
    assert str(mq.NUMBER) in run.why() and "merged" in run.why(), run.why()
    assert run.merges() == [{"number": mq.NUMBER, "method": "rebase", "match_head": seen}]
    assert len(run.merge_calls()) == 1, run.merge_calls()
    assert run.main_head() == seen and _merged(run) is True
    assert [run.github.pull(number)["state"] for number in mq.OTHERS] == ["OPEN", "OPEN"]

    run.submit(MERGE, channel="atlas")
    with pytest.raises(ValueError):
        run.carry_on()

    assert run.settled() == "completed"
    assert len(run.merge_calls()) == 1 and len(run.merges()) == 1, run.merge_calls()


@pytest.mark.parametrize("behaviour", [
    "lost_reply", "false_success", "pushed_after_the_question", "pushed_during_the_merge",
    "already_merged",
])
def test_a_lost_reply_or_a_false_success_is_neither_merged_twice_nor_read_as_merged(
    behaviour, started,
):
    # covers: BO-4600i-1-vii
    # angle: discrimination
    run = started()
    if behaviour == "already_merged":
        run.github.merged_elsewhere(mq.NUMBER)
        out = run.tell()
        assert out.status == "completed", (out.status, run.record().failure)
        assert run.listed() == [] and run.merge_calls() == []
        return
    run.ask()
    seen = run.github.pull(mq.NUMBER)["head"]
    if behaviour == "pushed_after_the_question":
        run.github.push_commit(mq.NUMBER)
    else:
        run.github.change(on_merge={"lost_reply": "lose_reply", "false_success": "false_success",
                                    "pushed_during_the_merge": "move_head"}[behaviour])
    main = run.main_head()

    run.submit(MERGE, channel="atlas")
    status = run.settled()

    if behaviour == "lost_reply":
        if status != "completed":
            run.carry_on()
        assert run.record().status.value == "completed", run.record().failure
        assert len(run.merge_calls()) == 1 and len(run.merges()) == 1, run.merge_calls()
        assert _merged(run) is True
        return
    assert status != "completed", run.why()
    assert _merged(run) is False
    assert run.merges() == [] and run.main_head() == main
    assert run.github.pull(mq.NUMBER)["state"] == "OPEN"
    for call in run.merge_calls():
        bound = " ".join(call)
        assert seen in bound, ("a merge was tried that is not bound to the seen commit", call)
    if behaviour == "false_success":
        assert len(run.merge_calls()) == 1, "the answer must have led to one merge call"


def test_leave_open_completes_the_run_and_leaves_the_pull_request_open(started):
    # covers: BO-4600i-1-vii
    # angle: discrimination
    run = started()
    run.ask()
    before, main = run.github.pull(mq.NUMBER), run.main_head()

    run.accepted({"choice_id": "leave_open"}, channel="atlas")

    assert run.settled() == "completed", (run.why(), run.record().failure)
    assert str(mq.NUMBER) in run.why() and re.search(r"\bopen\b", run.why()), run.why()
    run.assert_nothing_merged()
    assert not [call for call in run.github.calls() if call[:2] == ["pr", "close"]]
    assert run.github.pull(mq.NUMBER) == before and run.main_head() == main
    assert _merged(run) is False and run.listed() == []


def _admit_without_a_person_channel(run: mq.MergeRun, gate) -> None:
    """Write the ledger entry a library call writes: a human actor, no channel."""
    from kernel.contracts import schema_ids
    from kernel.interaction.core import RunFacts, WaitingPoint, admit, check_answer

    store = run.project.store()
    packet = store.load_interaction(run.run_id, gate.interaction_id)
    waiting = WaitingPoint(interaction_id=packet.id, gate_id=gate.gate_id,
                           choices=tuple(packet.choices), free_text_allowed=False)
    raw = {"run_id": run.run_id, "interaction_id": packet.id,
           "expected_state_revision": packet.state_revision,
           "actor": {"id": "library-caller", "kind": "human"},
           "response_schema_id": schema_ids.HUMAN_ANSWER, "response": MERGE}
    facts = RunFacts(run.run_id, issued=frozenset({packet.id}))
    made = admit(store, run.run_id, raw, lambda: check_answer(raw, waiting, facts))
    assert made.created, made.verdict


def test_only_a_persons_answer_recorded_by_the_interaction_core_merges(started):
    # covers: BO-4600i-1-vii
    # angle: discrimination
    run = started()
    gate = run.ask()
    from kernel.graphs.build_run.request import BuildRefused, DecisionRefused

    def refused_and_waiting() -> None:
        assert not run.ledger().exists(), "an answer was recorded"
        assert run.record().status.value == "waiting_human", run.why()
        run.assert_nothing_merged()

    run.monkeypatch.setenv("CLAUDECODE", "1")
    code, answer = run.command(
        "submit", run.run_id, run.interaction_id, "0", stdin=json.dumps(MERGE))
    run.monkeypatch.delenv("CLAUDECODE")
    assert code == 2 and answer["reason"]["code"] == "channel_unverified", answer
    refused_and_waiting()

    code, answer = run.command("submit", run.run_id, run.interaction_id, "0", "--channel",
                               "atlas", "--proof", "0" * 64, stdin=json.dumps(MERGE))
    assert code == 2, answer
    refused_and_waiting()

    for action in ("merge", "leave_open", "request_changes"):
        with pytest.raises(DecisionRefused):
            sup.graph().resume_build_run(
                run.run_id, {"gate_id": gate.gate_id, "action": action},
                install_root=run.project.install)
        refused_and_waiting()

    _admit_without_a_person_channel(run, gate)
    try:
        run.carry_on()
    except BuildRefused:
        pass  # refusing and staying as it is are both right
    assert run.record().status.value == "waiting_human", run.why()
    run.assert_nothing_merged()

    proven = started("second")
    proven.ask()
    proven.accepted(MERGE, channel="atlas")
    assert proven.settled() == "completed", proven.record().failure
    assert len(proven.merges()) == 1 and len(proven.merge_calls()) == 1
