"""DK-900f-1-i: an agent's answer through the same way in is refused and takes no slot."""

from __future__ import annotations

import json

import pytest

from tests.kernel.integration.run_answer import _support as sup
from tests.kernel.run_list_support import snapshot


@pytest.mark.parametrize("response", [sup.PLAIN, {"free_text": ""}, {"nonsense": True}],
                         ids=["well-formed", "empty", "unknown-field"])
def test_session_answer_refused_as_channel_unverified_not_unreadable(
        project, monkeypatch, response):
    # covers: DK-900f-1-i
    # angle: discrimination
    """A gate that parses before it checks the channel reports the two bad answers wrongly."""
    project.seed()
    monkeypatch.setenv("CLAUDECODE", "1")

    reason = project.submit(response=response).refused("channel_unverified")

    assert "person channel" in reason["text"]
    project.assert_still_waiting()


@pytest.mark.parametrize(("marker", "channel"), [
    ("CLAUDECODE", "session"), ("CODEX_THREAD_ID", "session"), (None, "unverified")])
def test_refusal_is_appended_to_events_with_channel_session(
        project, monkeypatch, marker, channel):
    # covers: DK-900f-1-i
    # angle: real_artifact
    project.seed()
    if marker:
        monkeypatch.setenv(marker, "1")
    before = snapshot(project.run_dir())

    project.submit().refused("channel_unverified")
    project.submit().refused("channel_unverified")

    events = project.store().read_events_strict(sup.RUN)
    assert [(e.kind, e.refs.get("interaction_id"), e.refs.get("channel")) for e in events] == [
        ("interaction.rejected", sup.QID, channel)] * 2, "one event per attempt"
    assert all(e.at.utcoffset() is not None for e in events)
    after = snapshot(project.run_dir())
    assert {name for name in after if after[name] != before.get(name)} <= {
        "events.jsonl", "run.lock"}, "a refused attempt changed the run"


def test_terminal_answer_is_accepted_after_a_session_refusal(project):
    # covers: DK-900f-1-i
    # angle: criterion
    project.seed()
    with project.monkeypatch.context() as patch:
        patch.setenv("CLAUDECODE", "1")
        project.submit().refused("channel_unverified")

    project.answer(sup.RUN, sup.ANSWER)[0].ok()

    assert project.entry()["channel"] == "terminal"
    project.finished()


def test_run_command_answer_without_proof_exits_with_refusal_json(project):
    # covers: DK-900f-1-i
    # angle: reachability
    project.seed()

    answered = project.finish(
        project.popen(project.submit_args(), session=True), json.dumps(sup.PLAIN))

    answered.refused("channel_unverified")
    project.assert_still_waiting()


def test_refused_session_answer_takes_no_ledger_slot_and_run_keeps_waiting(project):
    # covers: DK-900f-1-i
    # angle: criterion
    project.seed()
    project.submit("atlas", proof="0" * 64).refused("channel_unverified")
    project.assert_still_waiting()
