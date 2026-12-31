"""DK-900b-2-ix: a build run goes on after one incomplete answer of the test writer."""

from __future__ import annotations

import json

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.producers import _page_support as pages
from tests.kernel.integration.model_step.test_dk_900b_2_v_asked_once_more import _boundary

pytestmark = pytest.mark.shared_layout_reader

STEP = "write_failing_tests"
UNLISTED = "unit_tests/_empty_note.txt"


def _answer(**unlisted: str) -> str:
    """The test writer's answer; `unlisted` texts are in contents but not in the file list."""
    unobserved = {"available": False, "command": "python -m pytest " + _answers.TEST_PATH,
                  "report": None, "summary": None}
    return json.dumps({
        "output": {"tests": [_answers.TEST_PATH], "red_evidence": unobserved},
        "contents": {_answers.TEST_PATH: _answers.test_file("red"), **unlisted}})


def _start(project, monkeypatch, answers):
    """Start a build run whose test writer is Claude; only its process is replaced."""
    project.settings.write_text(json.dumps({
        "default": {"provider": "scripted", "model_tier": "tier-under-test"},
        "steps": {STEP: {"provider": "claude", "model_tier": "standard"}},
    }), encoding="utf-8")
    monkeypatch.delenv("ANTHROPIC_DEFAULT_SONNET_MODEL", raising=False)
    sup.scenario(project, monkeypatch)
    calls = _boundary(monkeypatch, answers)
    return calls, sup.start(project)


def _outcomes(project) -> list[str]:
    return [step.outcome for step in project.steps() if step.node_id == STEP]


def test_the_run_goes_on_after_one_incomplete_answer(project, monkeypatch):
    # covers: DK-900b-2-ix
    # angle: reachability
    calls, outcome = _start(project, monkeypatch, [_answer(**{UNLISTED: ""}), _answer()])

    assert outcome.status == "waiting_host", project.record().failure
    assert len(calls) == 2
    assert "## refused_answer" not in calls[0]["input"]
    assert "## refused_answer" in calls[1]["input"] and UNLISTED in calls[1]["input"]
    assert _outcomes(project) == ["failed", "completed"]
    assert project.nodes().count("implement") == 1
    assert not (project.workspace / UNLISTED).exists()


def test_a_second_incomplete_answer_stops_the_run(project, monkeypatch):
    # covers: DK-900b-2-ix
    # angle: discrimination
    calls, outcome = _start(project, monkeypatch, [_answer(**{UNLISTED: ""})])

    assert outcome.status == "failed"
    failure = project.record().failure
    assert (failure.node, failure.code) == (STEP, "output_rejected")
    assert failure.restartable
    assert len(calls) == 2
    assert _outcomes(project) == ["failed", "failed"]
    assert "implement" not in project.nodes()
    assert not (project.workspace / _answers.TEST_PATH).exists()


def test_a_page_author_is_asked_again_for_an_empty_page(install, tmp_path, monkeypatch):
    # covers: DK-900b-2-ix
    # angle: boundary
    project = pages.make_page_project(install, tmp_path)
    empty = {pages.PAGE: "\n"}
    author = pages.answer_with(project, monkeypatch, empty, empty, {pages.PAGE: pages.GOOD})

    assert sup.start(project).status == "failed"

    assert "is empty" in pages.failure(project).remedy
    assert len(author.cases) == 2
