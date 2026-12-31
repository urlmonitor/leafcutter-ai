"""DK-900f-1-v: a passed-on answer is recorded as such, continues the run and stays visible."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from tests.kernel.integration.run_answer import _driver
from tests.kernel.integration.run_answer import _support as sup
from tests.kernel.integration.run_relay import _support as rel

SESSIONS = [("CLAUDECODE", "claude_code"), ("CODEX_THREAD_ID", "codex")]


def _hold(project: sup.Project) -> None:
    """Keep the continuation from ending, so the change the answer wrote can be read."""
    (project.workspace / _driver.HOLD).touch()


def _release(project: sup.Project) -> None:
    (project.workspace / _driver.RELEASE).touch()


@pytest.mark.parametrize(("marker", "kind"), SESSIONS)
def test_relayed_answer_is_recorded_with_the_persons_words_and_the_session(project, marker, kind):
    # covers: DK-900f-1-v
    # angle: real_artifact
    project.seed()

    answered = rel.relay(project, marker=marker).ok()

    entry = project.entry()
    passed_on = {"passed_on_by": kind, "words": rel.WORDS, "said_at": "2026-03-02T08:15:00Z"}
    assert entry["channel"] == "relayed" and entry["relay"] == passed_on
    assert entry["answerer"] is None, "no person channel was verified"
    assert entry["submission"]["actor"]["kind"] == "human"
    assert entry["submission"]["response"] == sup.PLAIN
    assert (answered["accepted"], answered["replayed"], answered["channel"]) == (
        True, False, "relayed")
    assert answered["relay"] == passed_on
    project.finished()


def test_relay_needs_no_terminal_and_no_prompt(project):
    # covers: DK-900f-1-v
    # angle: real_artifact
    """The command as its own process whose input is a pipe, as an agent's shell starts it."""
    project.seed()

    done = project.finish(
        project.popen(["relay", sup.RUN, sup.QID, "0"], session=True), rel.body())

    assert done.ok()["channel"] == "relayed"
    assert project.entry()["relay"]["words"] == rel.WORDS
    project.finished()


def test_escaped_umlauts_are_recorded_as_the_real_characters(project):
    # covers: DK-900f-1-v
    # angle: real_artifact
    """Pure ASCII on the pipe, so no shell can damage it."""
    project.seed()
    raw = ('{"answer": {"free_text": "f\\u00fcr beide"}, '
           '"words": "Ja, f\\u00fcr beide F\\u00e4lle \\ud83d\\udc4d", '
           '"said_at": "' + rel.SAID + '"}')
    assert raw.isascii()

    project.finish(
        project.popen(["relay", sup.RUN, sup.QID, "0"], session=True), raw).ok()

    entry = project.entry()
    assert entry["relay"]["words"] == "Ja, für beide Fälle \U0001f44d"
    assert entry["submission"]["response"] == {"free_text": "für beide"}
    project.finished()


def test_the_run_goes_on_with_the_relayed_answer_once(project):
    # covers: DK-900f-1-v
    # angle: criterion
    project.seed()
    project.seed(sup.OTHER_RUN)
    project.submit("terminal", run_id=sup.OTHER_RUN).ok()
    twin = project.finished(sup.OTHER_RUN)

    rel.relay(project).ok()

    report = project.finished()
    ids = {"run_id", "interaction_id"}
    assert {k: v for k, v in report["answer"].items() if k not in ids} == {
        k: v for k, v in twin["answer"].items() if k not in ids}
    assert (report["status_at_resume"], report["recorded"]) == ("running", True)
    again = rel.relay(project, words="Ja, wie gesagt.").ok()
    assert again["replayed"] is True and again["relay"]["words"] == rel.WORDS
    project.finished()


def test_list_status_and_result_show_who_passed_the_answer_on(project):
    # covers: DK-900f-1-v
    # angle: criterion
    project.seed()
    rel.relay(project).ok()
    project.finished()

    seen = rel.shown(project)

    (item,) = seen["status"] or [None]
    assert item is not None, "status does not show the relayed answer"
    assert {key: item[key] for key in item if key not in ("decided_by", "asked_at")} == {
        "interaction_id": sup.QID, "answer": sup.PLAIN, "channel": "relayed",
        "passed_on_by": "claude_code", "words": rel.WORDS, "said_at": rel.SAID_UTC,
        "recorded_at": "2026-03-02T08:20:00+00:00"}
    assert item["decided_by"].startswith("human:") and item["asked_at"]
    assert seen["list"] == seen["result"] == [item]


def test_every_passed_on_answer_of_a_run_is_shown_oldest_first(project):
    # covers: DK-900f-1-v
    # angle: boundary
    """The second question has the smaller id, so an order by id is a wrong one."""
    from kernel.graphs.answering import operations

    second = "int-0000000000000001"
    project.seed()
    with project.monkeypatch.context() as patch:
        patch.setattr(operations, "_go_on", lambda *args, **kwargs: None)
        rel.relay(project, words="erstens").ok()
    rel.ask(project, second, datetime.now(UTC))

    rel.relay(project, interaction_id=second, words="zweitens", at="2026-03-02T09:00:00Z").ok()

    project.finished()
    seen = rel.shown(project)
    assert [(item["interaction_id"], item["words"]) for item in seen["status"] or []] == [
        (sup.QID, "erstens"), (second, "zweitens")]
    assert seen["list"] == seen["result"] == seen["status"]


def test_the_last_change_names_the_session_and_not_the_person(project):
    # covers: DK-900f-1-v
    # angle: discrimination
    project.seed()
    _hold(project)

    rel.relay(project).ok()

    change = project.call("status", sup.RUN).ok()["last_status_change"]
    assert (change["by"], change["channel"]) == ("session", "relayed")
    assert rel.WORDS in change["why"] and "passed on" in change["why"]
    assert "person answered" not in change["why"]
    _release(project)
    project.finished()


def test_a_terminal_answer_is_never_shown_as_passed_on(project):
    # covers: DK-900f-1-v
    # angle: discrimination
    project.seed()
    project.answer(sup.RUN, sup.ANSWER)[0].ok()
    project.finished()
    before = project.ledger().read_bytes()

    again = rel.relay(project).ok()

    assert (again["replayed"], again["channel"], "relay" in again) == (True, "terminal", False)
    assert project.ledger().read_bytes() == before
    assert "relay" not in project.entry(), "older installs refuse a field they do not know"
    assert rel.shown(project) == {"list": None, "status": None, "result": None}


@pytest.mark.parametrize(("first", "channel", "by"), [
    ("relay", "relayed", "session"), ("terminal", "terminal", "person")])
def test_repeating_a_recorded_answer_keeps_the_channel_it_was_recorded_with(
        project, first, channel, by):
    # covers: DK-900f-1-v
    # angle: boundary
    """The first command died before the run went on; the other way in starts the run."""
    from kernel.graphs.answering import operations

    project.seed()
    _hold(project)
    ways = {"relay": lambda: rel.relay(project), "terminal": lambda: project.submit("terminal")}
    with project.monkeypatch.context() as patch:
        patch.setattr(operations, "_go_on", lambda *args, **kwargs: None)
        ways.pop(first)().ok()
    assert project.saved()["status"] == "waiting_human"

    (other,) = ways.values()
    again = other().ok()

    assert (again["replayed"], again["channel"]) == (True, channel)
    change = project.saved()["last_status_change"]
    assert (change["by"], change["channel"]) == (by, channel)
    _release(project)
    project.finished()


@pytest.mark.parametrize(("channel", "with_words", "answerer"), [
    ("relayed", False, False), ("terminal", True, False), ("atlas", True, False),
    (None, True, False), ("relayed", True, True)])
def test_the_ledger_refuses_a_mixed_up_entry(project, channel, with_words, answerer):
    # covers: DK-900f-1-v
    # angle: failure
    from kernel.persistence.base import SubmissionRecord

    project.seed()
    rel.relay(project).ok()
    project.finished()
    entry = project.entry()
    SubmissionRecord.model_validate(entry)

    mixed = {**entry, "channel": channel}
    if not with_words:
        del mixed["relay"]
    if answerer:
        mixed["answerer"] = entry["submission"]["actor"]

    with pytest.raises(ValidationError):
        SubmissionRecord.model_validate(mixed)
