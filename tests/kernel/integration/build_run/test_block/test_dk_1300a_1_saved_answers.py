"""DK-1300a-1: an answer saved without its question's id, and one the red check's question cannot read."""

# criterion: DK-1300a-1
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langgraph.types import Command, interrupt
import pytest

from kernel.graphs import runtime
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.test_block import _small_flow as small
from tests.kernel.integration.build_run.test_block._small_flow import GREEN, RED

pytestmark = pytest.mark.shared_layout_reader


def _asked(project: sup.Project, patch: pytest.MonkeyPatch) -> Any:
    """A build run that waits at the question of the red check; the third tests are right."""
    sup.scenario(project, patch)
    small.author(patch, [GREEN, GREEN, RED])
    outcome = sup.start(project)
    assert outcome.status == "waiting_human", project.record().failure
    return outcome


def _answer(project: sup.Project, action: str) -> Any:
    return sup.graph().resume_build_run(
        sup.RUN_ID, {"gate_id": small.QUESTION, "action": action}, install_root=project.install)


def _resumed_with(patch: pytest.MonkeyPatch, change: Callable[[dict], dict]) -> None:
    """What the graph is resumed with is changed on its way."""
    from kernel.graphs.build_run import answer, api

    for module in (answer, api):
        patch.setattr(module, "Command", lambda resume: Command(resume=change(dict(resume))))


def _before_the_test_block(patch: pytest.MonkeyPatch) -> None:
    """The step and the resume value of a build run from before answers named their question."""
    from kernel.graphs.build_run import gate_steps

    def red_decision(env: Any, state: Any) -> dict[str, Any]:
        decision = interrupt({"gate_id": small.QUESTION})
        runtime.record_step(env.store, env.run_id, small.QUESTION, "gate",
                            attempt=state["red_runs"])
        return {"decision": decision["action"]}

    patch.setattr(gate_steps, "red_decision", red_decision)
    _resumed_with(patch, lambda resume: {"action": resume["action"]})


@pytest.mark.parametrize("action", ["retry", "redraft", "cancel"])
def test_an_answer_saved_without_its_question_is_carried_out(
        project, monkeypatch, caplog, action):
    # covers: DK-1300a-1
    # angle: boundary
    """The earlier code took the answer and died before its record; the new code replays it."""
    _asked(project, monkeypatch)
    real = runtime.record_step

    def full_disk(*args: Any, **more: Any) -> Any:
        if args[2] == small.QUESTION:
            raise OSError("disk full")
        return real(*args, **more)

    with monkeypatch.context() as patch:
        _before_the_test_block(patch)
        patch.setattr(runtime, "record_step", full_disk)
        with pytest.raises(OSError, match="disk full"):
            _answer(project, action)
    small.author(monkeypatch, [RED])

    outcome = sup.graph().continue_build_run(sup.RUN_ID, install_root=project.install)

    assert "decides nothing" not in caplog.text, "the saved answer itself counts"
    assert outcome.status == {
        "retry": "waiting_human", "redraft": "waiting_host", "cancel": "cancelled"}[action]
    assert project.nodes().count("red_gate") == (2 if action == "cancel" else 3)
    writers = [call for call in project.calls if call["role"] == "test-writer"]
    assert len(writers) == (3 if action == "redraft" else 2)


def test_an_answer_to_another_question_does_not_cancel_the_build_run(project, monkeypatch):
    # covers: DK-1300a-1
    # angle: failure
    asked = _asked(project, monkeypatch).gate
    before = project.nodes()
    with monkeypatch.context() as patch:
        _resumed_with(patch, lambda resume: {**resume, "interaction_id": "int-of-another"})
        outcome = _answer(project, "cancel")

    assert outcome.status == "waiting_human", project.record().last_status_change
    assert outcome.gate == asked, "it waits at the same question"
    assert project.nodes() == before
    assert (project.workspace / _answers.TEST_PATH).is_file()


def test_the_build_run_takes_the_right_answer_after_one_that_decided_nothing(
        project, monkeypatch):
    # covers: DK-1300a-1
    # angle: failure
    """The recorded answer stands in the ledger; continuing the run carries it out."""
    _asked(project, monkeypatch)
    with monkeypatch.context() as patch:
        _resumed_with(patch, lambda resume: {**resume, "interaction_id": "int-of-another"})
        _answer(project, "redraft")
    small.author(monkeypatch, [RED])

    outcome = sup.graph().continue_build_run(sup.RUN_ID, install_root=project.install)

    assert outcome.status == "waiting_host", project.record().failure


@pytest.mark.parametrize("unreadable", ["retry", {}, {"interaction_id": "x"}, 7])
def test_an_answer_the_block_cannot_read_decides_nothing(project, monkeypatch, unreadable):
    # covers: DK-1300a-1
    # angle: failure
    made = small.flow(project, monkeypatch, [GREEN, GREEN, RED]).start()
    before = (project.nodes(), made.questions())

    made._drive(Command(resume=unreadable))

    assert made.waiting == ("red_decision",), "it still waits at the same question"
    assert (project.nodes(), made.questions()) == before
    made.answer("redraft")
    assert made.waiting == () and made.values["cancelled"] is False
