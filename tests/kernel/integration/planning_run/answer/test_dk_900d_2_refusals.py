"""DK-900d-2 / DK-900f-1: what the planning route refuses before anything is recorded."""

from __future__ import annotations

from typing import Any

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.answer import _support as ans

pytestmark = pytest.mark.shared_layout_reader


def _refused(run: ans.Waiting, response: dict[str, str], *said: str,
             interaction_id: str | None = None) -> None:
    """Submit and require the route's refusal, telling how to answer, with nothing changed."""
    steps = run.node_ids()

    code, answer = run.submit(response, interaction_id=interaction_id)

    assert code == 2 and answer["reason"]["code"] == "answer_refused", answer
    text = answer["reason"]["text"]
    assert all(word in text for word in said), (said, text)
    run.assert_nothing_recorded(steps, interaction_id)


_FINAL: dict[str, ans.Waiting] = {}


@pytest.fixture
def final_gate(install, tmp_path_factory, monkeypatch) -> ans.Waiting:
    """One run at the final gate, shared by the refusals: none of them may change it."""
    if "run" not in _FINAL:
        base = tmp_path_factory.mktemp("final-gate")
        own = ans.private_install(install, base)
        with pytest.MonkeyPatch.context() as patch:
            _FINAL["run"] = ans.waiting_at(own, base, patch, "test_design")
    ans.prepare_environment(monkeypatch)
    _FINAL["run"].monkeypatch = monkeypatch
    return _FINAL["run"]


@pytest.mark.parametrize(("response", "said"), [
    ({"choice_id": "approve"}, "priority: "),
    ({"choice_id": "approve", "free_text": "priority: urgent"}, "priority: "),
    ({"choice_id": "approve", "free_text": "high"}, "priority: "),
    ({"free_text": "looks good to me"}, "approve"),
], ids=["no-priority", "unknown-priority", "priority-without-its-label", "text-without-choice"])
def test_the_final_gate_refuses_an_answer_it_cannot_apply_and_says_how_to_answer(
        response: dict[str, str], said: str, final_gate):
    # covers: DK-900d-2
    # covers: DK-900f-1
    # angle: failure
    levels = ("critical", "high", "medium", "low") if said == "priority: " else ("cancel",)

    _refused(final_gate, response, said, *levels)


@pytest.mark.parametrize("response", [
    {"choice_id": "force"},
    {"choice_id": "yes"},
    {"free_text": "approve it"},
    {},
], ids=["covered-gate-choice", "unknown-choice", "free-text-without-choice", "empty"])
def test_the_route_check_refuses_a_response_without_an_offered_choice(response, waiting):
    # covers: DK-900d-2
    # angle: failure
    """The route's own check, whatever the submission core already refuses."""
    run = waiting("mockdata")
    from kernel.graphs.planning.answer import check

    steps = run.node_ids()
    with pytest.raises(ValueError) as refused:
        check(run.run_id, dict(response), install_root=run.project.install)

    assert "approve" in str(refused.value) and "cancel" in str(refused.value)
    run.assert_nothing_recorded(steps)
    check(run.run_id, {"choice_id": "approve"}, install_root=run.project.install)
    run.assert_nothing_recorded(steps)


def _break(run: ans.Waiting, how: str) -> tuple[str, Any]:
    """Change the workspace; return what the refusal must name and how to undo it."""
    workspace = run.project.workspace
    if how == "branch":
        sup.git(workspace, "checkout", "-q", "-b", "somewhere-else")
        return sup.BRANCH, lambda: sup.git(workspace, "checkout", "-q", sup.BRANCH)
    name = sup.MOCK_DATA_FILE if how == "listed-file" else f"{sup.AC_STORE}/stray.yaml"
    path = workspace / name
    before = path.read_bytes() if path.is_file() else None
    path.write_text("{}\n", encoding="utf-8", newline="\n")
    return name, lambda: path.unlink() if before is None else path.write_bytes(before)


@pytest.mark.parametrize("how", ["branch", "listed-file", "unlisted-file"])
def test_an_approval_the_workspace_cannot_take_is_refused_until_it_is_put_back(how, waiting):
    # covers: DK-900d-2
    # angle: discrimination
    run = waiting("mockdata")
    named, undo = _break(run, how)

    _refused(run, {"choice_id": "approve"}, named)

    undo()
    run.accepted({"choice_id": "approve"})
    assert run.settled() == "waiting_human", run.record().failure
    assert run.node_ids()[-1] == "open_gate_po"


def test_a_question_the_checkpoint_does_not_wait_at_is_not_recorded(waiting):
    # covers: DK-900d-2
    # angle: discrimination
    """The record says the run waits, but its checkpoint is at the author step, not at a gate."""
    from kernel.contracts import Choice, HumanQuestion
    from kernel.contracts.enums import RunStatus

    run = waiting("mockdata")
    run.project.allow(author_po=1)  # read again by the step, so the product owner never starts
    stopped = sup.answer(run.project, run.outcome)
    assert stopped.status == "failed", stopped.status
    store = run.project.store()
    stray = "int-00000000000000ff"
    store.save_interaction(run.run_id, HumanQuestion(
        id=stray, work_item_id="work-00000000000000ff", question="An old question?",
        choices=[Choice(id=c, label=c, consequences="c") for c in ("approve", "cancel")],
        free_text_allowed=False, state_revision=0))
    store.update_run(run.record().model_copy(
        update={"status": RunStatus.WAITING_HUMAN, "failure": None}))

    _refused(run, {"choice_id": "approve"}, interaction_id=stray)
