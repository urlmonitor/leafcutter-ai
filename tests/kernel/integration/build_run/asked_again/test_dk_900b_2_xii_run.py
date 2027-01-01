"""DK-900b-2-xii: a build run goes on after its coder once named a file it may not give."""

from __future__ import annotations

import json

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.model_step.test_dk_900b_2_v_asked_once_more import _boundary

pytestmark = pytest.mark.shared_layout_reader

STEP = "implement"
UNDECLARED = "scripts/folder_density.py"
CODE = f"# {_answers.AC_ID}\n{_answers.AFTER}"


def _answer(**further: str) -> str:
    """The coder's answer; `further` files are listed and given beside the declared one."""
    contents = {_answers.SOURCE_PATH: CODE, **further}
    unobserved = {"available": False, "command": "python -m pytest " + _answers.TEST_PATH,
                  "report": None, "summary": None}
    return json.dumps({"output": {"files": list(contents), "consumed_tests": [_answers.TEST_PATH],
                                  "evidence": unobserved}, "contents": contents})


def _start(project, monkeypatch, answers):
    """Start a build run whose coder is Claude; only its process is replaced."""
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


def test_the_run_goes_on_after_one_undeclared_file(project, monkeypatch):
    # covers: DK-900b-2-xii
    # angle: reachability
    calls, outcome = _start(
        project, monkeypatch, [_answer(**{UNDECLARED: CODE}), _answer()])

    assert outcome.status == "waiting_host", project.record().failure
    assert len(calls) == 2
    assert "## refused_answer" in calls[1]["input"] and UNDECLARED in calls[1]["input"]
    assert _outcomes(project) == ["failed", "completed"]
    assert not (project.workspace / UNDECLARED).exists()


def test_a_second_undeclared_file_stops_the_run(project, monkeypatch):
    # covers: DK-900b-2-xii
    # angle: discrimination
    calls, outcome = _start(project, monkeypatch, [_answer(**{UNDECLARED: CODE})])

    assert outcome.status == "failed"
    failure = project.record().failure
    assert (failure.node, failure.code) == (STEP, "output_rejected")
    assert failure.restartable and UNDECLARED in failure.remedy
    assert len(calls) == 2
    assert _outcomes(project) == ["failed", "failed"]
    assert not (project.workspace / UNDECLARED).exists()
