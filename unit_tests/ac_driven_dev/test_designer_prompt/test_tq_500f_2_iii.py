"""
MODULE: unit_tests/ac_driven_dev/test_designer_prompt/test_tq_500f_2_iii.py
GOAL: TQ-500f-2-iii - a wrong-version name that describes a defect in a test (a vacuous fixture,
    an assertion that reads the source) is kept out of must_catch by the test designer, its
    code-side counterpart is named instead, and the preparer (test-breaker) answers such a name
    could_not_prepare with fixed wording.
BUSINESS CONTEXT: A test-defect name can never become a faithful change to the code, so a drive
    that receives one can only stop on could_not_prepare. The rule keeps it out where the list is
    written; the preparer wording is the backstop that tells a reader the requirement is wrong.
ARCHITECTURE: The rule is a judgement, so its behaviour is proven by the agent eval pair
    test-designer-test-defect / test-designer-test-defect-without-rule (scripts/evals/,
    run_agent_eval.py, informational CI job). These tests pin the repeatable half: the rule's
    paragraph and bullets in the template, the preparer's fixed reason, the prompts the agents
    actually receive (real render CLI), and the wiring of the eval pair.
"""

from __future__ import annotations

import json
import re

from unit_tests.ac_driven_dev.test_designer_prompt import _file_findings_prompt_support as S

RULE_QUESTION = "can a change to the code under test be this name?"
FIXED_REASON = (
    "names a defect in a test rather than in the code; the requirement must be corrected, "
    "not the code or the tests"
)
RENDER_RECORD = "ACD-2500e-2"
EVAL_CONFIG = S.REPO / "scripts" / "evals" / "agent_eval_config.json"
WITH_ENTRY = "test-designer-test-defect"
WITHOUT_ENTRY = "test-designer-test-defect-without-rule"


def rule_block(body: str) -> str:
    """The rule paragraph plus the bullet list that follows it, flattened."""
    procedure = S.section_titled(body, "Test Design Procedure")
    start = procedure.find("Before you write a name into `must_catch`")
    assert start >= 0, "the Test Design Procedure has no paragraph putting the question to a must_catch name"
    end = procedure.find("\n\nNever touch these fields", start)
    assert end > start, "the rule's bullet list is not followed by the protected-fields paragraph"
    return S.flat(procedure[start:end])


def test_designer_puts_one_question_to_every_name_and_uses_no_keyword_list() -> None:
    # covers: TQ-500f-2-iii
    # angle: criterion
    """The rule is the single question, stated as never a word or leading-phrase list."""
    block = rule_block(S.template("test-designer"))
    assert RULE_QUESTION in block, "the rule must be put as the one question"
    assert "single question is the whole rule" in block
    assert re.search(r"never a word list or a leading-phrase list", block)
    assert "no keyword filter in any form" in block


def test_designer_keeps_a_name_that_mentions_a_test_when_a_code_change_can_be_it() -> None:
    # covers: TQ-500f-2-iii
    # angle: boundary
    """The C5 control: mentioning a fixture, an assertion or a test does not make a name a test defect."""
    block = rule_block(S.template("test-designer"))
    assert re.search(
        r"mentions a fixture, an assertion or a test stays a must_catch name whenever a change "
        r"to the code under test can be that name", block,
    ), "the rule must keep names about tests when the code under test can be that name"
    assert "matches assertions by position" in block, "the rule must give the code-that-inspects-tests example"


def test_designer_replaces_a_left_out_name_once_and_keeps_its_concern_in_the_description() -> None:
    # covers: TQ-500f-2-iii
    # angle: criterion
    """A failing name is left out, its code-side counterpart named without a duplicate, the concern kept."""
    block = rule_block(S.template("test-designer"))
    for needle in (
        "Leave it out of must_catch",
        "Name instead the wrong version of the code that the defective test would let through",
        "exact string after trimming and case-folding), do not add it a second time",
        "in the description of that test_spec entry",
        "Never write a left-out name to must_catch, in_scope_files or declared_replacements",
    ):
        assert needle in block, f"the rule's bullets lack: {needle!r}"


def test_breaker_answers_a_test_defect_name_could_not_prepare_with_the_fixed_reason() -> None:
    # covers: TQ-500f-2-iii
    # angle: criterion
    """The preparer backstop: a test-defect name is could_not_prepare with wording a reader can tell apart."""
    item = S.paragraph_with(S.template("test-breaker"), "could_not_prepare", "defect in a test")
    assert FIXED_REASON in item, "the could_not_prepare reason for a test defect must be the fixed wording"
    assert "the code has no such behaviour" in item, "the wording must be set apart from the no-such-behaviour reason"


def test_breaker_stays_read_only() -> None:
    # covers: TQ-500f-2-iii
    # angle: boundary
    """The backstop changes no tool: the preparer still has Read only."""
    raw = (S.AGENTS_DIR / "test-breaker.md").read_text(encoding="utf-8")
    frontmatter = re.match(r"\A---\r?\n(.*?)\r?\n---\r?\n", raw, re.DOTALL)
    assert frontmatter, "test-breaker.md has no frontmatter"
    tools = re.search(r"^tools:\s*(.+)$", frontmatter.group(1), re.MULTILINE)
    assert tools and tools.group(1).strip() == "Read"


def test_rendered_prompts_carry_the_rule_and_the_backstop(tmp_path) -> None:
    # covers: TQ-500f-2-iii
    # angle: reachability
    """The prompts the agents receive (real render CLI) carry the rule paragraph and the fixed reason."""
    designer = S.rendered_prompt_paragraphs("test-designer", RENDER_RECORD, tmp_path / "designer")
    assert any(RULE_QUESTION in p for p in designer), "the rendered test-designer prompt lacks the rule"
    breaker = S.rendered_prompt_paragraphs("test-breaker", RENDER_RECORD, tmp_path / "breaker")
    assert any(FIXED_REASON in p for p in breaker), "the rendered test-breaker prompt lacks the fixed reason"


def test_eval_pair_differs_only_in_the_template_and_the_fixture_lacks_the_rule() -> None:
    # covers: TQ-500f-2-iii
    # angle: seam
    """The with/without eval entries share set, axes and threshold; only the without template lacks the rule."""
    agents = json.loads(EVAL_CONFIG.read_text(encoding="utf-8"))["agents"]
    with_cfg, without_cfg = agents[WITH_ENTRY], agents[WITHOUT_ENTRY]
    shared = ("eval_set", "scoring_mode", "label_axes", "response_label_field", "threshold", "model")
    assert {k: with_cfg[k] for k in shared} == {k: without_cfg[k] for k in shared}
    assert with_cfg["template"] == "templates/agents/test-designer.md"
    fixture = S.REPO / without_cfg["template"]
    assert fixture.is_file(), f"{without_cfg['template']} is missing"
    assert RULE_QUESTION not in S.flat(fixture.read_text(encoding="utf-8")), "the without fixture must lack the rule"
    assert RULE_QUESTION in S.flat(S.template("test-designer"))
