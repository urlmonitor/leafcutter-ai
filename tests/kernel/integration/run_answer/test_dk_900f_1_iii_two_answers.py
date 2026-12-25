"""DK-900f-1-iii: the first recorded answer wins; the second learns who answered and when."""

from __future__ import annotations

import json
from datetime import datetime

from tests.kernel.integration.run_answer import _support as sup
from tests.kernel.run_list_support import snapshot

FIRST_AT = "2026-12-21T10:20:00Z"
SECOND_AT = "2026-12-21T10:20:05Z"


def _instant(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def test_two_channels_only_first_answer_recorded_and_run_continues_once(project):
    # covers: DK-900f-1-iii
    # angle: criterion
    project.seed()
    project.submit("atlas", at=FIRST_AT).ok()
    second = {"free_text": "labelled live run"}
    project.submit("terminal", response=second, at=SECOND_AT).refused("not_pending")
    assert project.entry()["submission"]["response"]["free_text"] == sup.ANSWER
    assert project.finished()["answer"]["response"]["free_text"] == sup.ANSWER
    assert len(list(project.pid_dir.glob("*.pid"))) == 1, "a second continuation started"


def test_second_answer_refusal_names_channel_atlas_and_recorded_time(project):
    # covers: DK-900f-1-iii
    # angle: criterion
    """The terminal listed the question before Atlas answered it, as two open screens do."""
    project.seed()
    seen: dict[str, object] = {}

    def atlas_answers() -> None:
        project.submit("atlas", at=FIRST_AT).ok()
        seen["ledger"] = (project.ledger().read_bytes(), project.ledger().stat().st_mtime_ns)
        seen["lines"] = list(person.lines)

    person = sup.Person(sup.RUN, sup.later(atlas_answers, "labelled live run"))
    answered = project.call("answer", console=person, at=SECOND_AT)

    reason = answered.refused("not_pending")
    assert "already answered" in reason["text"]
    assert reason["channel"] == "atlas"
    assert _instant(reason["recorded_at"]) == _instant(FIRST_AT)
    assert (project.ledger().read_bytes(), project.ledger().stat().st_mtime_ns) == seen["ledger"]
    assert project.entry()["submission"]["response"]["free_text"] == sup.ANSWER
    assert project.finished()["answer"]["response"]["free_text"] == sup.ANSWER


def test_recorded_answer_is_unchanged_by_the_second_attempt(project):
    # covers: DK-900f-1-iii
    # angle: real_artifact
    """Refusing by run state first would hide who answered."""
    project.seed()
    project.submit("atlas", at=FIRST_AT).ok()
    project.finished()
    before = snapshot(project.run_dir())

    second = {"free_text": "labelled live run"}
    reason = project.submit("terminal", response=second).refused("not_pending")

    assert reason["channel"] == "atlas"
    assert _instant(reason["recorded_at"]) == _instant(FIRST_AT)
    assert snapshot(project.run_dir())[f"submissions/{sup.QID}.json"] == \
        before[f"submissions/{sup.QID}.json"]
    assert len(project.resumes()) == 1


def test_identical_resend_is_a_replay_that_continues_nothing(project):
    # covers: DK-900f-1-iii
    # angle: boundary
    project.seed()
    project.submit("atlas").ok()
    project.finished()
    workers = len(list(project.pid_dir.glob("*.pid")))

    again = project.submit("atlas").ok()

    assert again["replayed"] is True
    assert len(list(project.pid_dir.glob("*.pid"))) == workers, "a second worker started"


def test_second_answer_through_cli_subprocess_is_refused_with_stable_code(project):
    # covers: DK-900f-1-iii
    # angle: reachability
    project.seed()
    bodies = {"atlas": sup.PLAIN, "terminal": {"free_text": "labelled live run"}}
    calls = [(project.submit_args(c, response=b), json.dumps(b)) for c, b in bodies.items()]
    processes = [(project.popen(args), body) for args, body in calls]

    results = [project.finish(process, body) for process, body in processes]

    assert sorted(r.code for r in results) == [0, 2], [r.out for r in results]
    next(r for r in results if r.code == 2).refused("not_pending")
    report = project.finished()
    assert report["answer"]["response"] == project.entry()["submission"]["response"]
