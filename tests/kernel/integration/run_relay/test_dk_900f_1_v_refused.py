"""DK-900f-1-v: what is not passed on, and why."""

from __future__ import annotations

from datetime import UTC, datetime
import json
from typing import Any

import pytest

from kernel.contracts.enums import RunStatus
from tests.kernel.integration.run_answer import _driver
from tests.kernel.integration.run_answer import _support as sup
from tests.kernel.integration.run_relay import _support as rel
from tests.kernel.run_list_support import snapshot

CHOICES = ("approve", "edit", "cancel")
PLAIN_JSON = json.dumps(sup.PLAIN)


@pytest.mark.parametrize(("parts", "code"), [
    ({"words": rel.LEFT_OUT}, "person_words_missing"),
    ({"words": None}, "person_words_missing"),
    ({"words": ""}, "person_words_missing"),
    ({"words": " \n\t "}, "person_words_missing"),
    ({"words": ["ja"]}, "person_words_missing"),
    ({"words": "ja" * 2001}, "relay_invalid"),
    ({"said_at": rel.LEFT_OUT}, "said_at_invalid"),
    ({"said_at": "gestern"}, "said_at_invalid"),
    ({"said_at": 1772439300}, "said_at_invalid"),
    ({"said_at": "2026-03-02T08:15:00"}, "said_at_invalid"),
    ({"said_at": "0001-01-01T00:00:00+14:00"}, "said_at_invalid"),
    ({"said_at": "2026-03-02T08:20:01Z"}, "said_at_invalid"),
], ids=["no-words", "null-words", "empty-words", "blank-words", "words-no-text", "too-long",
        "no-time", "no-date", "a-number", "no-offset", "before-all-time", "in-the-future"])
def test_a_relay_that_lacks_what_makes_it_honest_is_refused(project, parts, code):
    # covers: DK-900f-1-v
    # angle: failure
    project.seed()

    reason = rel.relay(project, **parts).refused(code)

    named = {"person_words_missing": "words", "said_at_invalid": "said_at",
             "relay_invalid": "4000"}[code]
    assert named in reason["text"]
    project.assert_still_waiting()


def test_words_said_right_now_are_taken(project):
    # covers: DK-900f-1-v
    # angle: boundary
    project.seed()

    rel.relay(project, said_at=rel.NOW, words="j" * 4000).ok()

    project.finished()


def test_only_an_agent_session_passes_an_answer_on(project):
    # covers: DK-900f-1-v
    # angle: failure
    project.seed()

    reason = rel.relay(project, marker=None).refused("not_an_agent_session")

    assert "leafcutter answer" in reason["text"]
    project.assert_still_waiting()


UMLAUT = json.dumps({"answer": sup.PLAIN, "words": "Ja, für beide", "said_at": rel.SAID},
                    ensure_ascii=False)


@pytest.mark.parametrize("raw", [
    UMLAUT.encode("cp1252"), UMLAUT.encode("utf-16"),
    UMLAUT.replace("ü", "\ufffd").encode("utf-8"), rel.body(words="f\ufffdr"),
    rel.body({"free_text": "f\ufffdr"}), rel.body(said_at="\ufffd"),
], ids=["windows-bytes", "utf-16", "replaced", "replaced-escaped", "in-the-answer",
        "in-another-text"])
def test_damaged_text_is_refused_and_says_how_to_send_it(project, raw):
    # covers: DK-900f-1-v
    # angle: failure
    project.seed()

    reason = rel.relay(project, raw=raw).refused("relay_text_damaged")

    assert "\\u00fc" in reason["text"]
    project.assert_still_waiting()


def test_undamaged_utf8_is_taken(project):
    # covers: DK-900f-1-v
    # angle: boundary
    project.seed()

    rel.relay(project, raw=b"\xef\xbb\xbf" + UMLAUT.encode("utf-8")).ok()

    assert project.entry()["relay"]["words"] == "Ja, für beide"
    project.finished()


MERGE_CHOICES = ("merge", "request_changes", "leave_open")
MERGE = {"choice_id": "merge"}
ASKED = datetime(2026, 3, 2, 8, 0, tzinfo=UTC)
BEFORE = "2026-03-02T07:59:59.999999Z"


def _asks_to_merge(project: sup.Project, asked_at: datetime = ASKED) -> None:
    """A run that waits at a merge question asked at a known time."""
    project.seed(choices=MERGE_CHOICES, free_text=False)
    rel.ask(project, sup.QID, asked_at, *MERGE_CHOICES)


@pytest.mark.parametrize("answer", [MERGE, {"choice_id": " merge "}], ids=["plain", "spaces"])
def test_words_said_before_the_merge_question_do_not_merge(project, answer):
    # covers: DK-900f-1-v
    # angle: boundary
    _asks_to_merge(project)

    reason = rel.relay(project, answer, said_at=BEFORE).refused("words_before_question")

    assert reason["asked_at"] == ASKED.isoformat() and ASKED.isoformat() in reason["text"]
    project.assert_still_waiting()


def test_words_said_when_the_merge_question_stood_merge(project):
    # covers: DK-900f-1-v
    # angle: boundary
    _asks_to_merge(project)

    rel.relay(project, MERGE, said_at=ASKED.isoformat()).ok()

    assert project.finished()["answer"]["response"] == MERGE


@pytest.mark.parametrize("choice", ["request_changes", "leave_open"])
def test_earlier_words_still_carry_the_answers_that_do_not_merge(project, choice):
    # covers: DK-900f-1-v
    # angle: discrimination
    _asks_to_merge(project)

    rel.relay(project, {"choice_id": choice}, said_at=BEFORE).ok()

    project.finished()


def test_a_merge_asked_again_needs_new_words(project):
    # covers: DK-900f-1-v
    # angle: boundary
    """The words were said after the first merge question and before the second."""
    from kernel.graphs.answering import operations

    again, between = "int-0000000000000001", "2026-03-02T08:05:00Z"
    _asks_to_merge(project)
    with project.monkeypatch.context() as patch:
        patch.setattr(operations, "_go_on", lambda *args, **kwargs: None)
        rel.relay(project, MERGE, said_at=between).ok()
    rel.ask(project, again, datetime(2026, 3, 2, 8, 10, tzinfo=UTC), *MERGE_CHOICES)

    rel.relay(project, MERGE, interaction_id=again, said_at=between).refused(
        "words_before_question")
    project.assert_still_waiting(interaction_id=again)
    rel.relay(project, MERGE, interaction_id=again, said_at="2026-03-02T08:11:00Z").ok()

    project.finished()


def _signed_off(project: sup.Project) -> None:
    (project.run_dir() / "manual_done.json").write_text(json.dumps({
        "run_id": sup.RUN, "marked_at": "2026-03-01T10:00:00Z", "reason": "done by hand"}),
        encoding="utf-8")


@pytest.mark.parametrize(("answer", "names", "code"), [
    (sup.PLAIN, {"interaction_id": "int-00000000000000ff"}, "forged_id"),
    (sup.PLAIN, {"revision": 7}, "stale_revision"),
    (sup.PLAIN, {"run_id": "gr-plan-9999"}, "run_not_found"),
    ({"choice_id": "merge"}, {}, "semantic_invalid"),
    ({"choice_id": "approve", "free_text": "aber anders"}, {}, "semantic_invalid"),
    ({"nonsense": True}, {}, "schema_invalid"),
    ({"free_text": _driver.REFUSE_WORDS}, {}, "answer_refused"),
    (sup.PLAIN, {"signed": True}, "run_signed_off"),
], ids=["other-question", "old-revision", "no-such-run", "not-offered", "note-not-taken",
        "no-answer-object", "refused-by-the-route", "signed-off"])
def test_relay_refuses_what_submit_refuses_for_the_same_reason(project, answer, names, code):
    # covers: DK-900f-1-v
    # angle: criterion
    names = dict(names)
    takes_text = code != "semantic_invalid"
    project.seed(choices=("approve", "edit"), free_text=takes_text)
    if names.pop("signed", False):
        _signed_off(project)

    from_atlas = project.submit("atlas", response=answer, **names).refused(code)
    passed_on = rel.relay(project, answer, **names).refused(code)

    assert passed_on == from_atlas
    project.assert_still_waiting()


def test_repeating_an_earlier_answer_does_not_answer_the_open_question(project):
    # covers: DK-900f-1-v
    # angle: criterion
    from kernel.graphs.answering import operations

    project.seed()
    with project.monkeypatch.context() as patch:
        patch.setattr(operations, "_go_on", lambda *args, **kwargs: None)
        rel.relay(project).ok()
    later = "int-0000000000000204"
    rel.ask(project, later, datetime.now(UTC))

    assert rel.relay(project).ok()["replayed"] is True

    project.assert_still_waiting(interaction_id=later)


@pytest.mark.parametrize(("first", "channel"), [("relay", "relayed"), ("submit", "terminal")])
def test_the_first_answer_wins_whichever_way_it_came(project, first, channel):
    # covers: DK-900f-1-v
    # angle: criterion
    project.seed()
    other = {"free_text": "only a labelled live run"}
    if first == "relay":
        rel.relay(project).ok()
    else:
        project.submit("terminal").ok()
    recorded = project.ledger().read_bytes()

    if first == "relay":
        reason = project.submit("terminal", response=other).refused("not_pending")
    else:
        reason = rel.relay(project, other).refused("not_pending")

    assert (reason["reason"], reason["channel"]) == ("conflicting_duplicate", channel)
    assert project.ledger().read_bytes() == recorded
    assert project.finished()["answer"]["response"] == sup.PLAIN


TWICE = ('{"answer": {"free_text": "a"}, "answer": {"free_text": "b"}, "words": "ja", '
         '"said_at": "' + rel.SAID + '"}')


@pytest.mark.parametrize("raw", [
    "", "ja", "[" + rel.body() + "," + rel.body() + "]", rel.body([sup.PLAIN, sup.PLAIN]),
    rel.body(also={"int-0000000000000204": sup.PLAIN}), rel.body(channel="terminal"),
    rel.body(answer=rel.LEFT_OUT), TWICE, rel.body(words="\ud800"),
], ids=["nothing", "no-json", "two-requests", "two-answers", "another-question", "a-channel",
        "no-answer", "the-same-key-twice", "broken-text"])
def test_one_call_passes_on_one_answer(project, raw):
    # covers: DK-900f-1-v
    # angle: boundary
    project.seed()

    rel.relay(project, raw=raw).refused("relay_invalid")

    project.assert_still_waiting()


@pytest.mark.parametrize("args", [
    (sup.QID,), ("--channel", "terminal"), ("--yes", "1")], ids=["more", "channel", "option"])
def test_relay_takes_no_further_argument(project, args):
    # covers: DK-900f-1-v
    # angle: boundary
    project.seed()

    rel.relay(project, more_args=args).refused("usage")

    project.assert_still_waiting()


@pytest.mark.parametrize("answer", [
    {"choice_id": "cancel"}, {"choice_id": " cancel "},
    {"choice_id": "cancel", "free_text": "weg damit"}], ids=["plain", "spaces", "note"])
def test_the_gates_cancel_choice_is_not_passed_on(project, answer):
    # covers: DK-900f-1-v
    # angle: boundary
    project.seed(choices=CHOICES)

    reason = rel.relay(project, answer).refused("cancel_not_relayed")

    assert "leafcutter answer" in reason["text"]
    project.assert_still_waiting()
    project.answer(sup.RUN, "cancel")[0].ok()
    project.finished()


def test_a_decision_run_takes_no_relayed_answer(project):
    # covers: DK-900f-1-v
    # angle: boundary
    run_id = "run-0123456789abcdef"
    project.seed(run_id, run_kind="decision", route=None)
    before = snapshot(project.run_dir(run_id))

    rel.relay(project, run_id=run_id).refused("run_not_answerable_here")

    assert snapshot(project.run_dir(run_id)) == before


def _calls(project: sup.Project) -> dict[str, Any]:
    """The old ways in, each asked to act for a session or as `relayed`."""
    proof = project.proof("relayed")
    channel = ("--channel", "relayed", "--proof", proof)
    submit = ("submit", sup.RUN, sup.QID, "0")
    return {
        "agent_session": ("answer",), "channel_unverified": submit, "usage": (*submit, *channel),
        "cancel-usage": ("cancel", sup.RUN, *channel),
        "cancel-channel_unverified": ("cancel", sup.RUN)}


def test_the_old_ways_in_stay_closed_to_a_session(project):
    # covers: DK-900f-1-v
    # angle: discrimination
    project.seed()
    calls = _calls(project)
    project.monkeypatch.setenv("CLAUDECODE", "1")

    for name, args in calls.items():
        console = sup.Person(sup.RUN, sup.ANSWER) if args == ("answer",) else None
        project.call(*args, stdin=PLAIN_JSON, console=console).refused(
            name.removeprefix("cancel-"))

    project.assert_still_waiting()
    assert project.store().get_run(sup.RUN).status is RunStatus.WAITING_HUMAN
