"""DK-900d-3 beyond the business-analyst gate: every gate that follows an authoring step takes
"edit", an empty text is refused, the limit comes from configuration, and a process that dies
after the answer loses no feedback."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.answer import _support as ans

pytestmark = pytest.mark.shared_layout_reader

FEEDBACK = "Say what happens when the plant stays sold out."


def _at_gate(project: Any, monkeypatch: Any, stage: str) -> Any:
    """A run of every stage, waiting at the gate of ``stage`` (driven in this process)."""
    sup.scenario(project, monkeypatch, needs=_answers.FULL_SET)
    return sup.advance_to(project, sup.start(project), stage)


def _hand_back(project: Any, outcome: Any, action: str, feedback: str = FEEDBACK) -> Any:
    return sup.graph().resume_planning_run(
        outcome.run_id, {"gate_id": outcome.gate.gate_id, "action": action,
                         "feedback": feedback}, install_root=project.install)


def _drafted(project: Any, stage: str) -> list[Any]:
    return [step for step in project.steps() if step.node_id == f"author_{stage}"]


@pytest.mark.parametrize("stage", ["mockdata", "mockup", "flow", "po", "itpo", "test_design"])
def test_every_gate_after_an_authoring_step_takes_edit_and_then_redraft(
        stage, project, monkeypatch):
    # covers: DK-900d-3
    # angle: criterion
    first = _at_gate(project, monkeypatch, stage)
    assert first.gate.choices == ("approve", "edit", "cancel")

    again = _hand_back(project, first, "edit")

    assert (again.status, again.gate and again.gate.stage) == ("waiting_human", stage), (
        project.record().failure)
    assert again.gate.choices == ("approve", "redraft", "cancel")
    assert again.gate.interaction_id != first.gate.interaction_id
    assert len(_drafted(project, stage)) == 2
    goal = project.calls[-1]["goal"]
    assert f"## feedback\n{FEEDBACK}" in goal and "## proposals\n" in goal
    ids = sup.graph().read_planning_state(
        again.run_id, install_root=project.install)["ac_ids"]
    assert len(ids) == len(set(ids))

    following = sup.answer(project, again)

    assert following.status in ("waiting_human", "completed"), project.record().failure
    if following.gate:
        assert following.gate.choices == ("approve", "edit", "cancel"), "the limit is per gate"
        assert "## feedback" not in project.calls[-1]["goal"], "feedback of an earlier stage"


@pytest.mark.parametrize(("limit", "offered"), [
    (0, ("approve", "redraft", "cancel")), (2, ("approve", "edit", "cancel"))])
def test_the_edit_limit_is_read_from_the_configuration(limit, offered, project, monkeypatch):
    # covers: DK-900d-3
    # angle: boundary
    settings = json.loads(project.settings.read_text(encoding="utf-8"))
    project.settings.write_text(
        json.dumps({**settings, "edits_per_gate": limit}), encoding="utf-8")
    outcome = _at_gate(project, monkeypatch, "mockdata")

    if limit:
        outcome = _hand_back(project, outcome, "edit")

    assert outcome.gate.choices == offered


@pytest.mark.parametrize("response", [
    {"choice_id": "edit"},
    {"choice_id": "edit", "free_text": "   "},
    {"choice_id": "approve", "free_text": "but shorter"},
], ids=["edit-without-text", "edit-blank-text", "approve-with-text"])
def test_an_answer_whose_text_is_missing_or_would_be_dropped_is_refused(
        response, install, tmp_path, monkeypatch):
    # covers: DK-900d-3
    # angle: failure
    run = ans.waiting_at(install, tmp_path, monkeypatch, "mockdata")
    steps = run.node_ids()

    code, refused = run.submit(response)

    assert code != 0 and refused["reason"]["code"] == "answer_refused", refused
    assert "edit -- <what to change>" in refused["reason"]["text"]
    run.assert_nothing_recorded(steps)


def _assert_drafted_with_the_feedback(run: ans.Waiting) -> None:
    assert run.settled() == "waiting_human", run.record().failure
    (call,) = run.worker_calls()
    assert f"## feedback\n{FEEDBACK}" in call["assignment"]["goal"]


def test_resume_applies_an_edit_recorded_by_a_process_that_died(install, tmp_path, monkeypatch):
    # covers: DK-900d-3
    # angle: failure
    run = ans.waiting_at(install, tmp_path, monkeypatch, "mockdata")
    run.accepted({"choice_id": "edit", "free_text": FEEDBACK}, worker=ans.DEAD_WORKER)
    assert run.worker_calls() == []

    code, resumed = run.command("resume", run.run_id)

    assert code == 0, resumed
    _assert_drafted_with_the_feedback(run)


class _Killed(BaseException):
    """The process ends inside the model step: nothing handles it."""


def test_continuing_a_run_killed_during_the_edit_step_keeps_the_feedback(project, monkeypatch):
    # covers: DK-900d-3
    # angle: failure
    from kernel.standalone_agent import providers

    first = _at_gate(project, monkeypatch, "mockdata")
    with monkeypatch.context() as dying:
        def die(*_: Any) -> Any:
            raise _Killed

        for name in list(providers._FAMILIES):
            dying.setitem(providers._FAMILIES, name, die)
        with pytest.raises(_Killed):
            _hand_back(project, first, "edit")

    again = sup.graph().continue_planning_run(first.run_id, install_root=project.install)

    assert (again.status, again.gate and again.gate.stage) == ("waiting_human", "mockdata"), (
        project.record().failure)
    assert f"## feedback\n{FEEDBACK}" in project.calls[-1]["goal"]
    assert again.gate.choices == ("approve", "redraft", "cancel"), "the edit counted once"
