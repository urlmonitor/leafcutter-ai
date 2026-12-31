"""
MODULE: unit_tests/ac_driven_dev/test_designer_prompt/test_tq_500f_2_iv.py
GOAL: TQ-500f-2-iv - the test designer puts a wrong-version name only at a test that would fail
    under it.
BUSINESS CONTEXT: Two build runs stopped at the wrong-version check with right code and tests,
    because a name stood at a test that could not notice the change.
ARCHITECTURE: The placement is a judgement, shown by the eval test-designer-placement
    (local_only). These tests pin the repeatable half: the rule's text, the rendered prompt and
    the wiring of the eval set.
"""

from __future__ import annotations

import json

from unit_tests.ac_driven_dev.test_designer_prompt import _file_findings_prompt_support as S

QUESTION = "with exactly this entry's set-up, as its description states it, would this test fail if the code were changed that way?"


def rule_block() -> str:
    """The placement paragraph plus its bullets, flattened."""
    procedure = S.section_titled(S.template("test-designer"), "Test Design Procedure")
    start = procedure.find("Place each name by asking")
    assert start >= 0, "the Test Design Procedure has no placement question for must_catch names"
    end = procedure.find("Before you write a name into", start)
    assert end > start, "the placement rule does not stand before the test-defect question"
    return S.flat(procedure[start:end])


def test_designer_places_a_name_only_where_the_test_would_fail() -> None:
    # covers: TQ-500f-2-iv
    # angle: criterion
    """The question is put to every name, and every test carrying a name must fail under it."""
    block = rule_block()
    assert QUESTION in block
    assert "every test that carries the name must fail under it" in block


def test_designer_says_where_the_two_gate_names_belong() -> None:
    # covers: TQ-500f-2-iv
    # angle: boundary
    """A drop-condition name needs X alone missing; "always allows" stays at one decision."""
    block = rule_block()
    for needle in (
        'For a gate condition, "drop the <X> condition" goes on an entry where only X is missing and the action must not happen',
        "A test that only shows the action happening cannot notice a dropped condition",
        '"the gate always allows" goes only on entries that test the same decision',
        'takes its own "drop the <X> condition"',
    ):
        assert needle in block, f"the placement rule lacks: {needle!r}"


def test_rendered_designer_prompt_carries_the_placement_rule(tmp_path) -> None:
    # covers: TQ-500f-2-iv
    # angle: reachability
    """The prompt the agent receives (real render CLI) carries the placement question."""
    rendered = S.rendered_prompt_paragraphs("test-designer", "ACD-2500e-2", tmp_path)
    assert any(QUESTION in paragraph for paragraph in rendered)


def test_eval_set_has_one_row_per_seen_fault() -> None:
    # covers: TQ-500f-2-iv
    # angle: seam
    """The eval entry runs the real template over a set with one row for each of the two faults."""
    agents = json.loads((S.REPO / "scripts/evals/agent_eval_config.json").read_text(encoding="utf-8"))["agents"]
    entry = agents["test-designer-placement"]
    assert entry["template"] == "templates/agents/test-designer.md"
    lines = (S.REPO / entry["eval_set"]).read_text(encoding="utf-8").splitlines()
    rows = {row["id"]: row["expected"] for row in map(json.loads, lines)}
    assert rows == {
        "tdp-separate-refusal": {"t1_has_name": True, "t2_has_name": True, "t3_has_name": False},
        "tdp-action-happens": {"t1_has_name": False, "t2_has_name": True, "t3_has_name": False},
    }
    assert sorted(entry["label_axes"]) == sorted(rows["tdp-action-happens"])
