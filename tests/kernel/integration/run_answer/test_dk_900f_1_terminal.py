"""DK-900f-1: the terminal command lists waiting questions, takes the answer and records it."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from kernel.contracts.enums import RunStatus
from kernel.graphs import run_control
from tests.kernel.integration.run_answer import _driver
from tests.kernel.integration.run_answer import _support as sup
from tests.kernel.run_list_support import ok, snapshot

SECOND_QUESTION = "Zweite Frage mit Umlauten (ü):\n  - eingerückte Zeile?"


def test_answer_command_lists_every_waiting_person_question_with_run_id(project):
    # covers: DK-900f-1
    # angle: criterion
    project.seed()
    project.seed(sup.OTHER_RUN, "int-0000000000000301", question=SECOND_QUESTION,
                 run_kind="build", choices=("retry", "cancel"), free_text=False)
    project.seed("gr-plan-0001", "int-0000000000000001", status=RunStatus.COMPLETED,
                 question="old question of a finished run")
    broken = project.log_root / "runs" / "gr-plan-0002"
    broken.mkdir(parents=True)
    (broken / "run.json").write_text("{not json", encoding="utf-8")
    before = snapshot(project.log_root)

    answered, person = project.answer(None)

    result = answered.ok()
    listed = {q["run_id"]: q for q in result["questions"]}
    assert set(listed) == {sup.RUN, sup.OTHER_RUN}, "exactly the waiting person questions"
    assert listed[sup.RUN]["question"] == sup.QUESTION
    assert listed[sup.RUN]["interaction_id"] == sup.QID
    assert [c["id"] for c in listed[sup.OTHER_RUN]["choices"]] == ["retry", "cancel"]
    for text in (sup.RUN, sup.OTHER_RUN, sup.QUESTION, SECOND_QUESTION, "retry"):
        assert text in person.shown, f"not shown to the person: {text!r}"
    assert result["answered"] is None and result["cancelled"] is None
    assert snapshot(project.log_root) == before, "leaving without an answer writes nothing"


def test_answer_command_prints_question_text_verbatim(project):
    # covers: DK-900f-1
    # angle: criterion
    text = f"{sup.QUESTION}  (\u00fc)\n\n  second line: a   b\t?"
    project.seed(question=text)
    answered, person = project.answer(None)
    assert answered.ok()["questions"][0]["question"] == text
    assert text in person.shown, "the text shown is not the text the run recorded"


def test_terminal_answer_recorded_once_with_channel_terminal_and_person(project):
    # covers: DK-900f-1
    # angle: real_artifact
    project.seed()

    answered, _ = project.answer(sup.RUN, sup.ANSWER)

    assert answered.ok()["answered"]["channel"] == "terminal"
    entry = project.entry()
    assert entry["channel"] == "terminal"
    assert entry["answerer"]["kind"] == "human" and entry["answerer"]["id"]
    assert entry["submission"]["response"]["free_text"] == sup.ANSWER
    assert entry["accepted_at"]
    assert [p.name for p in (project.run_dir() / "submissions").iterdir()] == [f"{sup.QID}.json"]
    project.finished()


@pytest.mark.parametrize(("typed", "choice", "text"), [
    ("approve", "approve", None),
    ("approve -- priority: p1", "approve", "priority: p1"),
    ("cancel the old cache first", None, "cancel the old cache first"),
])
def test_terminal_takes_choice_and_text_answers(project, typed, choice, text):
    # covers: DK-900f-1
    # angle: boundary
    project.seed(choices=("approve", "cancel"), free_text=True)
    project.answer(sup.RUN, typed)[0].ok()
    response = project.entry()["submission"]["response"]
    assert (response.get("choice_id"), response.get("free_text")) == (choice, text), response
    project.finished()


def test_answer_the_question_does_not_allow_is_not_recorded(project):
    # covers: DK-900f-1
    # angle: failure
    project.seed(choices=("approve",), free_text=False)
    answered, _ = project.answer(sup.RUN, "something else")
    answered.refused("semantic_invalid")
    project.assert_still_waiting()


def test_accepted_answer_continues_the_same_run_in_its_own_worker(project):
    # covers: DK-900f-1
    # angle: criterion
    project.seed()
    (project.workspace / _driver.HOLD).touch()

    project.answer(sup.RUN, sup.ANSWER)[0].ok()

    sup.wait_for(project.resumes, "the continuation to begin")
    [report] = project.resumes()
    assert report["pid"] != os.getpid(), "the answering command hosted the run's step"
    assert report["run_id"] == sup.RUN and report["recorded"] is True
    assert report["answer"]["response"]["free_text"] == sup.ANSWER
    assert report["answer"]["interaction_id"] == sup.QID
    assert project.saved()["status"] == "running", "an answered run no longer waits"
    assert ok(["list"], project.install, project.capsys)["runs"][0]["status"] == "running"
    assert project.answer(None)[0].ok()["questions"] == []
    (project.workspace / _driver.RELEASE).touch()
    project.finished()
    assert sorted(p.name for p in (project.log_root / "runs").iterdir()) == [sup.RUN]


def test_run_started_by_the_run_command_is_answered_and_continues(project):
    # covers: DK-900f-1
    # angle: seam
    """The real start and worker write the waiting run that the answer command reads."""
    started = project.call("run", _driver.ROUTE, "--workspace", str(project.workspace)).ok()
    run_id = started["run_id"]
    sup.wait_for(lambda: project.saved(run_id)["status"] == "waiting_human", "the question")

    answered, person = project.answer(run_id, sup.ANSWER)

    answered.ok()
    assert sup.QUESTION in person.shown
    report = project.finished(run_id)
    assert report["answer"]["response"]["free_text"] == sup.ANSWER


def test_status_names_the_terminal_answer_command_once_it_exists(project):
    # covers: DK-900f-1
    # angle: seam
    project.seed()
    assert {"answer", "submit", "cancel"} <= set(run_control.COMMANDS)
    where = ok(["status", sup.RUN], project.install, project.capsys)["where_to_answer"]
    assert where["terminal"] == {"command": "leafcutter answer"} and where["reason"] is None


@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX pseudo terminal")
def test_real_console_on_a_pseudo_terminal_takes_the_typed_answer(project):
    # covers: DK-900f-1
    # angle: deployed
    """No injected console: a real process whose stdin really is a terminal."""
    if sys.platform == "win32":
        return
    project.seed()
    master, slave = os.openpty()
    try:
        process = project.popen(["answer"], stdin=slave, stderr=subprocess.PIPE,
                                start_new_session=True)
        os.write(master, f"{sup.RUN}\n{sup.ANSWER}\n".encode())
        answered = project.finish(process)
    finally:
        os.close(master)
        os.close(slave)
    answered.ok()
    assert sup.QUESTION in answered.err
    assert project.entry()["channel"] == "terminal"
    project.finished()
