"""DK-900d-3: what a revising step is actually sent, and what stays when its draft is refused.

The draft travels once, unescaped, and only as far as the step's inputs do not already hold
it."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.edit.test_dk_900d_3_change_form import (
    _same,
    rebuild,
)
from tests.kernel.integration.planning_run.edit.test_dk_900d_3_other_gates import (
    FEEDBACK,
    _at_gate,
    _hand_back,
)

pytestmark = pytest.mark.shared_layout_reader

_FRAME_SENTENCE = 'When "goal" has a "## feedback" section, a person handed back your previous draft'
_DRAFTS = "\n\n## proposals\n### "


def _prompts(monkeypatch: Any) -> list[str]:
    """Record the complete live prompt of every step, as it is measured before the call."""
    from kernel.standalone_agent import providers

    seen: list[str] = []
    real = providers._prompt_text

    def noted(profile: Any, inputs: tuple[Any, ...]) -> str:
        seen.append(real(profile, inputs))
        return seen[-1]

    monkeypatch.setattr(providers, "_prompt_text", noted)
    return seen


@pytest.mark.parametrize("stage", ["mockdata", "ba", "itpo"])
def test_the_live_prompt_of_a_revision_holds_the_draft_once_and_unescaped(
        stage, project, monkeypatch):
    # covers: DK-900d-3
    # covers: DK-900b-2
    # angle: criterion
    outcome = _at_gate(project, monkeypatch, stage)
    handed_back = sup.graph().read_planning_state(
        outcome.run_id, install_root=project.install)["proposals"]
    seen = _prompts(monkeypatch)

    again = _hand_back(project, outcome, "edit")

    assert again.status == "waiting_human", project.record().failure
    prompt = seen[-1]
    assert _FRAME_SENTENCE in prompt and FEEDBACK in prompt
    _, found, drafts = prompt.partition(_DRAFTS)
    assert found, "the drafts are not set apart from the escaped user JSON"
    assert "\\n" not in drafts.split("\n### ")[0], "the draft is escaped"
    if stage == "itpo":
        assert "assigned_agent:" in drafts
        assert "criteria:" not in drafts, "the handed records are already an input of the step"
    if stage == "mockdata":
        assert "changes against the stored file" in drafts, "the stored dataset is an input"
        assert '"append to"' in prompt and '"order of"' in prompt, "how to read the changes"
        blocks = {block.split()[0]: f"### {block}" for block in drafts.split("\n\n### ")}
        for name, text in handed_back.items():
            stored = (project.workspace / "docs" / "product-truth" / name).read_text(
                encoding="utf-8")
            assert _same(rebuild(stored, blocks[name]), json.loads(text)), blocks[name]


def test_a_refused_revision_is_drafted_again_with_the_feedback_and_the_draft(
        project, monkeypatch):
    # covers: DK-900d-3
    # angle: failure
    from kernel.graphs.planning.checks import step
    from kernel.graphs.planning.request import StageStop

    first = _at_gate(project, monkeypatch, "po")
    real = step.scripts.check_rules

    def refuse_once(env: Any, root: Any, stage: str, node: str) -> None:
        monkeypatch.setattr(step.scripts, "check_rules", real)
        raise StageStop(node, kind="check_failed", code="made_up", remedy="FINDING-MARK")

    monkeypatch.setattr(step.scripts, "check_rules", refuse_once)
    stopped = _hand_back(project, first, "edit")
    assert stopped.status == "failed", stopped.status

    again = sup.graph().continue_planning_run(first.run_id, install_root=project.install)

    assert (again.status, again.gate and again.gate.stage) == ("waiting_human", "po")
    goal = project.calls[-1]["goal"]
    assert f"## feedback\n{FEEDBACK}" in goal
    assert "## proposals\n" in goal and "## check_findings\nFINDING-MARK" in goal
    sup.answer(project, again)
    records: dict[str, list[int]] = {}
    for record in project.steps():
        if record.outcome == "completed":
            records.setdefault(record.node_id, []).append(record.requested_attempt)
    assert records["author_po"] == [1, 2, 3]
    assert records["check_po"] == [1, 3]
    assert records["open_gate_po"] == [1, 2] == records["gate_po"]


def test_a_refused_choice_is_answered_with_the_choices_the_gate_offers_now(
        project, monkeypatch):
    # covers: DK-900d-3
    # angle: boundary
    again = _hand_back(project, _at_gate(project, monkeypatch, "mockdata"), "edit")

    with pytest.raises(ValueError) as refused:
        _hand_back(project, again, "edit")

    assert "offers approve, redraft, cancel" in str(refused.value)
