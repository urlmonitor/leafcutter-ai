"""BO-2000g-2 -- Comments entries that sign nothing off carry the one documented value ``feedback-id: (not-a-signoff)``.

The value is defined once, in one subsection of the signoff skill (heading contains ``not-a-signoff``). Every other
template or skill that uses it shows only the literal line in an example plus a pointer to that subsection. The seven
note examples are found by agent name plus body text, never by line number. Each text check is paired with synthetic
controls built from the real skill text, so the checks are known to fail on the wrong versions.
"""

from __future__ import annotations

import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _bo_2000g_12_support import (  # noqa: E402
    NOT_A_SIGNOFF_LINE,
    SIGNOFF_SKILL,
    TEMPLATES,
    agent_skill_files,
    deployed_agent_files,
    deployed_skill_files,
    examples_in,
    locate,
    outside_fences,
    placeholder_spellings,
    says_never_an_id_on_own_signoff,
    says_never_replaces_fallback,
    says_written_without_submission,
    sentences,
    subsections,
    template_lines,
)

VALUE = "not-a-signoff"
# name -> (file, agent, anchor text in the body)
NOTES = {
    "commit-audit": ("agents/commit.md", "commit", "Auto-authorized commit gate"),
    "supervisor-test-writer-skip": ("agents/ticket-supervisor.md", "ticket-supervisor",
                                    "test-writer phase skipped (non-code ticket)"),
    "supervisor-contract-shrinking": ("agents/ticket-supervisor.md", "ticket-supervisor", "contract-shrinking-warning:"),
    "epics-produces-trait": ("skills/building-epics/SKILL.md", "ticket-supervisor", "produces-trait-warning:"),
    "epics-contract-shrinking": ("skills/building-epics/SKILL.md", "ticket-supervisor", "contract-shrinking-warning:"),
    "epics-ac-validator-skip": ("skills/building-epics/SKILL.md", "ticket-supervisor", "ac-validator phase skipped"),
    "epics-test-writer-skip": ("skills/building-epics/SKILL.md", "ticket-supervisor",
                               "test-writer phase skipped (docs-only or config-only ticket)"),
}


def _skill() -> list[str]:
    return template_lines(SIGNOFF_SKILL)


def _definition(lines: list[str]) -> list[str]:
    found = subsections(lines, VALUE)
    assert len(found) == 1, f"signoff skill: expected exactly one subsection titled with {VALUE!r}, found {len(found)}"
    return found[0]


def definition_problems(lines: list[str]) -> list[str]:
    """Everything wrong with the one-definition rule for ``lines`` (an empty list means conforming)."""
    problems = []
    found = subsections(lines, VALUE)
    if len(found) != 1:
        return [f"{len(found)} subsections are titled with {VALUE}, expected exactly 1"]
    section = found[0]
    if NOT_A_SIGNOFF_LINE not in [s.strip() for s in section]:
        problems.append("the subsection never shows the literal line")
    title = section[0].lstrip("# ").replace("`", "").strip()
    rest = [ln for ln in lines if ln not in section]
    for ln in outside_fences(rest):
        if VALUE in ln and title not in ln.replace("`", ""):
            problems.append(f"{VALUE} is restated outside the subsection: {ln.strip()[:80]!r}")
    return problems


def test_signoff_skill_defines_not_a_signoff_in_exactly_one_subsection():
    # covers: BO-2000g-2
    # angle: criterion
    """One heading-delimited subsection defines the value; none, or a second one, fails."""
    lines = _skill()
    assert definition_problems(lines) == []
    # Controls built from the real text: no definition, and a second definition.
    assert definition_problems([ln for ln in lines if VALUE not in ln])[0].startswith("0 subsections")
    second = [*lines, "", "### A second note about not-a-signoff", NOT_A_SIGNOFF_LINE, "Same rule again."]
    assert definition_problems(second)[0].startswith("2 subsections")


def test_definition_says_it_is_written_without_calling_submit_feedback():
    # covers: BO-2000g-2
    # angle: criterion
    """A sentence inside the subsection says the value is written without calling the submission step."""
    lines = _skill()
    inside = sentences(_definition(lines)[1:])
    assert any(says_written_without_submission(s) for s in inside), f"no such sentence in the subsection: {inside}"
    # Control: the same sentence placed BEFORE the subsection does not count as part of it.
    hit = next(x for x in inside if says_written_without_submission(x))
    moved = [hit, "", "### Note entries (not-a-signoff)", NOT_A_SIGNOFF_LINE, "Nothing else."]
    assert not any(says_written_without_submission(x) for x in sentences(_definition(moved)[1:]))


def test_definition_forbids_use_on_own_phase_signoff_and_in_place_of_fallback():
    # covers: BO-2000g-2
    # angle: criterion
    """Two separate prohibitions, each asserted on its own so a subsection with only one fails."""
    inside = sentences(_definition(_skill())[1:])
    assert any(says_never_an_id_on_own_signoff(s) for s in inside), f"no 'never an id on own phase sign-off': {inside}"
    assert any(says_never_replaces_fallback(s) for s in inside), f"no 'never replaces the fallback': {inside}"
    # Controls: each predicate is selective, so a subsection holding only one of the two would fail the other.
    only_one = "It never stands in for an id on an entry that signs off the writing agent's own phase."
    assert says_never_an_id_on_own_signoff(only_one) and not says_never_replaces_fallback(only_one)
    other = "It never replaces the failure fallback on a phase sign-off whose submission failed."
    assert says_never_replaces_fallback(other) and not says_never_an_id_on_own_signoff(other)


def _users() -> dict[str, list[str]]:
    """Every agent/skill file other than the signoff skill that mentions the value."""
    users = {}
    for path in agent_skill_files():
        rel = path.relative_to(TEMPLATES).as_posix()
        text = path.read_text(encoding="utf-8")
        if rel != SIGNOFF_SKILL and VALUE in text:
            users[rel] = text.splitlines()
    return users


def restatements(lines: list[str]) -> list[str]:
    """Prose sentences, in paragraphs that mention the value, that restate the rule."""
    prose = "\n".join(outside_fences(lines))
    found = []
    for para in re.split(r"\n\s*\n", prose):
        if VALUE not in para:
            continue
        for s in sentences(para.splitlines()):
            if (says_written_without_submission(s) or says_never_an_id_on_own_signoff(s)
                    or says_never_replaces_fallback(s)):
                found.append(s)
    return found


def test_no_other_template_or_skill_restates_the_definition():
    # covers: BO-2000g-2
    # angle: criterion
    """Walk both trees: users show the literal line and a pointer to the signoff subsection, and restate nothing."""
    users = _users()
    expected = {"agents/commit.md", "agents/ticket-supervisor.md", "skills/building-epics/SKILL.md"}
    assert expected <= set(users), f"files that must use the value: missing {sorted(expected - set(users))}"
    title = _definition(_skill())[0].lstrip("# ").replace("`", "").strip()
    for rel, lines in users.items():
        assert NOT_A_SIGNOFF_LINE in [s.strip() for s in lines], f"{rel}: no example carries the literal line"
        assert title in "\n".join(lines).replace("`", ""), f"{rel}: no pointer to the signoff subsection {title!r}"
        assert restatements(lines) == [], f"{rel}: restates the rule: {restatements(lines)}"
    # Controls: a restating paragraph is caught, a pointer-only paragraph is not.
    assert restatements(["Entries marked not-a-signoff are written without calling submit_feedback.py."])
    assert not restatements([f"See the signoff skill, {title}.", NOT_A_SIGNOFF_LINE])


def _note(name: str):
    file, agent, anchor = NOTES[name]
    return locate(template_lines(file), agent, anchor, 0, file)


@pytest.mark.parametrize("name", sorted(NOTES))
def test_each_note_example_opens_with_exactly_not_a_signoff(name):
    # covers: BO-2000g-2
    # angle: criterion
    """The first body line, indentation removed, equals the literal; a variant, blank or later position fails."""
    example = _note(name)
    assert example.first == NOT_A_SIGNOFF_LINE, f"{example.file}:{example.line} first body line is {example.first!r}"
    assert example.body[0].lstrip() == NOT_A_SIGNOFF_LINE, "trailing text or a variant spelling is not the literal"
    if name.startswith("epics-") and name != "epics-produces-trait":
        assert example.heading.startswith("### <today> <time> — "), "pseudocode entries keep their heading spelling"
    # Controls: a blank line, or the literal in a later position, leaves the first body line wrong.
    heading = "### YYYY-MM-DD HH:MM — ticket-supervisor (status: ok)"
    assert examples_in([heading, "", NOT_A_SIGNOFF_LINE])[0].first is None
    assert examples_in([heading, "note text", NOT_A_SIGNOFF_LINE])[0].first == "note text"


@pytest.mark.parametrize("name", sorted(NOTES))
def test_note_examples_carry_no_placeholder_invented_id_or_fallback(name):
    # covers: BO-2000g-2
    # angle: criterion
    """No body line has a listed placeholder spelling, a concrete fb_ id or the failure fallback; one feedback-id line."""
    placeholders = placeholder_spellings(_skill())  # fails loudly while the list is missing
    example = _note(name)
    assert example.feedback_lines() == [NOT_A_SIGNOFF_LINE], f"{example.file}:{example.line}: {example.feedback_lines()}"
    for line in example.body:
        assert not any(p in line for p in placeholders), f"{example.file}:{example.line}: placeholder in {line!r}"
        assert not re.search(r"fb_\d{4}-\d{2}-\d{2}_|submit-failed", line), f"{example.file}:{example.line}: {line!r}"


def test_commit_audit_entry_carries_only_the_one_line_and_commit_keeps_its_own_signoff():
    # covers: BO-2000g-2
    # angle: criterion
    """commit.md's audit entry has exactly the note line plus its audit line, and its own sign-off section remains."""
    example = _note("commit-audit")
    assert list(example.body)[0] == NOT_A_SIGNOFF_LINE and len(example.body) == 2, example.body
    assert example.body[1].startswith("Auto-authorized commit gate:")
    text = "\n".join(template_lines("agents/commit.md"))
    assert "## Sign-off (when ticket_path is provided)" in text and "Load `.claude/skills/signoff/SKILL.md`" in text
    assert "completion_manifest" in text, "the commit agent still signs off its own phase with a manifest"
    assert len([e for e in examples_in(template_lines("agents/commit.md")) if e.feedback_lines()]) == 1


@pytest.mark.shared_layout_reader
def test_note_example_definition_reaches_the_deployed_prompts(shared_reference_layout):
    # covers: BO-2000g-2
    # angle: reachability
    """The DEPLOYED signoff skill has the one definition; the deployed ticket-supervisor opens its skip entry with it."""
    layout = shared_reference_layout
    skills = deployed_skill_files(layout, "signoff")
    supervisors = deployed_agent_files(layout, "ticket-supervisor")
    assert skills, f"no deployed signoff skill under {layout}"
    assert supervisors, f"no deployed ticket-supervisor prompt under {layout}"
    for skill in skills:
        assert definition_problems(skill.read_text(encoding="utf-8").splitlines()) == [], skill
    for supervisor in supervisors:
        lines = supervisor.read_text(encoding="utf-8").splitlines()
        example = locate(lines, "ticket-supervisor", "test-writer phase skipped (non-code ticket)", 0, str(supervisor))
        assert example.first == NOT_A_SIGNOFF_LINE, f"{supervisor}: first body line {example.first!r}"
