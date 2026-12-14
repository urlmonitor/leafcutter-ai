"""BO-2000g-1 -- every phase sign-off example an agent is told to copy opens its body with a feedback-id line.

The tests read the template SOURCES (templates/agents, templates/skills) and, for the one reachability test, the
DEPLOYED copies in the shared reference layout. Examples are found by agent name plus body text, never by line
number. The placeholder list and the illustration mark are read from the signoff skill's own subsections (see
``_bo_2000g_12_support`` for the conventions); a missing definition fails loudly and nothing is hard-coded.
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
    classify_value,
    deployed_agent_files,
    deployed_skill_files,
    examples_in,
    illustration_mark,
    locate,
    only_subsection,
    placeholder_spellings,
    template_lines,
)

SIGNOFF = SIGNOFF_SKILL
# name -> (file, agent, anchor text in the body, occurrence, body lines the example carried BEFORE the change)
NAMED = {
    "python-coder-red-baseline": ("agents/python-coder.md", "python-coder", "red_baseline_results:", 0, [
        "red_baseline_results:",
        "  - test_name: test_foo_raises_on_empty_input",
        "    result: green",
        "  - test_name: test_bar_returns_correct_shape",
        "    result: green"]),
    "test-writer-non-code-skip": ("agents/test-writer.md", "test-writer", "no production-code agent in this ticket", 0, [
        "no production-code agent in this ticket — no tests required (non-code ticket)"]),
    "status-checker-auto-close": ("agents/status-checker.md", "status-checker", "auto-closed: matched merge commit", 0, [
        "auto-closed: matched merge commit <sha>"]),
    "signoff-6.1-research-agent-before": (SIGNOFF, "research-agent", "Provided context bundle", 0, [
        "Provided context bundle on candle_horizon dependencies. No blockers found."]),
    "signoff-6.2-python-coder": (SIGNOFF, "python-coder", "Tests green.", 0, [
        "Implemented procedure_populate_features per spec §4. Tests green."]),
    "signoff-6.2-pr-reviewer": (SIGNOFF, "pr-reviewer", "This is a regression", 0, [
        "procedure_populate_features.sql:142 uses `WHERE last_evaluated > NOW()` but the fix in commit e41ff33 "
        "requires `>= NOW() - INTERVAL '1 year'`. This is a regression. Recommend respawning sql-coder with this "
        "finding as input."]),
    "signoff-6.3-architect-review": (SIGNOFF, "architect-review", "Approach approved", 0, [
        "Approach approved at the architecture level (extract a writer interface; thin adapter for live vs "
        "historic). Handing to python-coder for implementation; no further architectural review needed unless the "
        "writer interface needs more than 2 implementations."]),
}
LIVE = "agents/live-surface-tester.md"


def _example(name: str):
    file, agent, anchor, occ, _ = NAMED[name]
    return locate(template_lines(file), agent, anchor, occ, file)


def _skill_lines() -> list[str]:
    return template_lines(SIGNOFF)


@pytest.mark.parametrize("name", sorted(NAMED))
def test_named_signoff_examples_open_with_a_feedback_id_line(name):
    # covers: BO-2000g-1
    # angle: criterion
    """The line directly under the example's heading starts with ``feedback-id:`` (not blank, not the manifest)."""
    example = _example(name)
    assert example.first is not None and example.first.startswith("feedback-id:"), (
        f"{example.file}:{example.line} first body line is {example.first!r}, expected a feedback-id: line")


@pytest.mark.parametrize("name", sorted(NAMED))
def test_feedback_id_value_is_a_documented_placeholder_or_the_documented_fallback(name):
    # covers: BO-2000g-1
    # angle: criterion
    """The value is a code-span spelling from the skill's placeholder list; the fallback form is not accepted here."""
    placeholders = placeholder_spellings(_skill_lines())
    example = _example(name)
    first = example.first or ""
    assert first.startswith("feedback-id:"), f"{example.file}:{example.line} has no feedback-id first line: {first!r}"
    value = first.removeprefix("feedback-id:").strip()
    assert classify_value(value, placeholders) == "placeholder", (
        f"{example.file}:{example.line} value {value!r} is not one of {placeholders} (a corrected example uses a "
        f"placeholder, never the failure fallback, a concrete-looking id or TBD)")
    # Controls: the classifier separates the wrong versions from a listed spelling.
    assert classify_value(placeholders[0], placeholders) == "placeholder"
    for wrong, kind in (("TBD", "invalid"), ("fb_2026-05-08_aa112233", "invalid"), ("(not-a-signoff)", "invalid"),
                        ("(submit-failed)", "fallback"), ("(submit-failed:malformed-submission:complete)", "fallback")):
        assert classify_value(wrong, placeholders) == kind, wrong


@pytest.mark.parametrize("name", sorted(NAMED))
def test_pre_change_body_lines_survive_in_order_below_the_feedback_id_line(name):
    # covers: BO-2000g-1
    # angle: criterion
    """Body minus its first line equals the frozen pre-change body: same lines, order and relative indentation."""
    example = _example(name)
    frozen = NAMED[name][4]
    assert example.first is not None and example.first.startswith("feedback-id:"), (
        f"{example.file}:{example.line}: no feedback-id line first, so the body cannot be 'frozen lines below it'")
    assert list(example.body[1:]) == frozen, f"{example.file}:{example.line} body changed beyond the one inserted line"
    assert len(example.feedback_lines()) == 1, "exactly one feedback-id line is inserted"


def test_research_agent_before_entry_is_identical_to_its_after_copy():
    # covers: BO-2000g-1
    # angle: criterion
    """Signoff 6.1: the research-agent entry in the 'before' excerpt equals its copy in the 'after' excerpt."""
    before = _example("signoff-6.1-research-agent-before")
    after = locate(_skill_lines(), "research-agent", "Provided context bundle", 1, SIGNOFF)
    assert before.line < after.line
    assert (before.heading, before.body) == (after.heading, after.body), (
        f"before {before.body!r} differs from after {after.body!r}")
    assert before.first and before.first.startswith("feedback-id:")


@pytest.mark.parametrize("name", sorted(NAMED))
def test_no_phase_signoff_example_uses_not_a_signoff(name):
    # covers: BO-2000g-1
    # angle: criterion
    """Each named phase sign-off example carries exactly one feedback-id line, and it is not the note value."""
    example = _example(name)
    lines = example.feedback_lines()
    assert len(lines) == 1, f"{example.file}:{example.line} carries {len(lines)} feedback-id lines (expected 1)"
    assert lines[0] != NOT_A_SIGNOFF_LINE, f"{example.file}:{example.line} uses the note value on a phase sign-off"


# ---------------------------------------------------------------------------
# the heading-schema illustrations and their mark
# ---------------------------------------------------------------------------

ILLUSTRATIONS = {
    SIGNOFF: "### YYYY-MM-DD HH:MM — <agent-name> (status: ok|blocker|question|handoff)",
    "skills/ticket-authoring/SKILL.md": "### YYYY-MM-DD HH:MM — <agent-name> (status: ok|blocker|question|handoff)",
    "skills/building-epics/SKILL.md": "### YYYY-MM-DD HH:MM — <agent> (status: ok|handoff|blocker|question)",
}


def _marked(lines: list[str], text: str, mark: str) -> bool:
    """The illustrated heading still starts with ``text`` and carries the mark on its line or the line above."""
    idx = [i for i, ln in enumerate(lines) if ln.strip().startswith(text)]
    return len(idx) == 1 and (mark in lines[idx[0]] or (idx[0] > 0 and mark in lines[idx[0] - 1]))


@pytest.mark.parametrize("file", sorted(ILLUSTRATIONS))
def test_three_heading_schema_illustrations_carry_the_defined_mark(file):
    # covers: BO-2000g-1
    # angle: criterion
    """Each illustration carries the mark defined in the signoff skill, the mark is on nothing else, text unchanged."""
    mark = illustration_mark(_skill_lines())
    lines = template_lines(file)
    assert _marked(lines, ILLUSTRATIONS[file], mark), f"{file}: the illustration is unmarked or its text changed"
    # The mark never sits on, or directly above, a copyable example (a heading with a concrete agent name).
    copyable = [e for e in examples_in(lines, file) if not e.agent.startswith("<")]
    assert not [e for e in copyable if mark in e.heading or (e.line > 1 and mark in lines[e.line - 2])]
    # Controls: unmarked text and a mark two lines away are not accepted.
    assert not _marked([ILLUSTRATIONS[file]], ILLUSTRATIONS[file], mark)
    assert not _marked([mark, "x", ILLUSTRATIONS[file]], ILLUSTRATIONS[file], mark)


# ---------------------------------------------------------------------------
# the one placeholder list
# ---------------------------------------------------------------------------

SHIPPED = {
    "fb_<date>_<short-hash>": [("agents/live-surface-tester.md", 3), ("agents/user-surface-smoker.md", 2),
                               ("agents/documentation-verifier.md", 3)],
    "<fb_id>": [("skills/write-c4-diagram/SKILL.md", 1)],
    "fb_YYYY-MM-DD_XXXXXXXX": [("agents/test-writer.md", 1)],
}


def test_signoff_skill_holds_exactly_one_placeholder_list():
    # covers: BO-2000g-1
    # angle: criterion
    """One dedicated subsection lists the spellings as code spans; no other part of the skill lists them too."""
    lines = _skill_lines()
    spellings = placeholder_spellings(lines)  # fails when there is no subsection, or two
    assert len(spellings) == len(set(spellings)) >= 3, f"the list must hold at least the 3 shipped spellings: {spellings}"
    section = only_subsection(lines, "placeholder", "signoff skill")
    rest = [ln for ln in lines if ln not in section]
    other = {s for ln in rest for s in re.findall(r"`([^`\n]+)`", ln) if s in spellings}
    assert len(other) < 2, f"a second list of spellings exists outside the subsection: {sorted(other)}"


@pytest.mark.parametrize("spelling", sorted(SHIPPED))
def test_placeholder_list_includes_every_shipped_spelling(spelling):
    # covers: BO-2000g-1
    # angle: criterion
    """Each already-shipped spelling is in the list, and the templates that use it still do (unrewritten)."""
    assert spelling in placeholder_spellings(_skill_lines()), f"{spelling} missing from the signoff placeholder list"
    for file, count in SHIPPED[spelling]:
        used = [ln for ln in template_lines(file) if re.match(r"^\s*feedback-id: " + re.escape(spelling) + r"\s*$", ln)]
        assert len(used) == count, f"{file}: {len(used)} examples still use {spelling}, expected {count} (unrewritten)"


def test_every_placeholder_example_in_both_trees_uses_a_listed_spelling():
    # covers: BO-2000g-1
    # angle: criterion
    """Walk templates/agents and templates/skills: every placeholder-shaped feedback-id value is a listed spelling."""
    listed = placeholder_spellings(_skill_lines())
    pattern = re.compile(r"^\s*feedback-id:\s*(\S.*?)\s*$")
    seen: dict[str, list[str]] = {}
    for path in agent_skill_files():
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            m = pattern.match(line)
            if m and (m[1].startswith("<") or m[1].startswith("fb_")) and not re.match(r"^fb_\d{4}-", m[1]):
                seen.setdefault(m[1], []).append(f"{path.relative_to(TEMPLATES)}:{n}")
    assert seen, "no placeholder-carrying feedback-id line found at all (examined none): the walk is vacuous"
    unlisted = {value: where for value, where in seen.items() if value not in listed}
    assert not unlisted, f"feedback-id placeholder spellings missing from the signoff list: {unlisted}"
    assert set(SHIPPED) <= set(seen), f"expected the shipped spellings to be found by the walk, saw {sorted(seen)}"


# ---------------------------------------------------------------------------
# live-surface-tester skipped-run example
# ---------------------------------------------------------------------------

def _schema_examples():
    lines = template_lines(LIVE)
    start = next(i for i, ln in enumerate(lines) if ln.strip() == "## Signoff Comment Schema")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return examples_in(lines[start:end], LIVE)


def test_skipped_run_example_heading_carries_status_ok():
    # covers: BO-2000g-1
    # angle: criterion
    """The example whose body has the ``Skipped:`` line is headed ``(status: ok)``."""
    skipped = [e for e in _schema_examples() if any(b.startswith("Skipped:") for b in e.body)]
    assert len(skipped) == 1, f"expected exactly one skipped-run example, found {len(skipped)}"
    assert skipped[0].status == "ok", f"skipped-run heading status is {skipped[0].status!r}: {skipped[0].heading}"


def test_skipped_run_example_keeps_its_skipped_line_below_the_feedback_id_line():
    # covers: BO-2000g-1
    # angle: criterion
    """feedback-id first, the manifest, then the unchanged ``Skipped: <reason ...>`` line below it."""
    skipped = [e for e in _schema_examples() if any(b.startswith("Skipped:") for b in e.body)]
    assert len(skipped) == 1
    body = skipped[0].body
    assert body[0] == "feedback-id: fb_<date>_<short-hash>"
    assert body[-1] == "Skipped: <reason — Playwright unavailable | live_surface_testing.enabled: false>"
    assert body[1] == "completion_manifest:" and len(body) == 6, f"unexpected skipped-run body: {body!r}"


def test_other_live_surface_tester_examples_keep_their_status_values():
    # covers: BO-2000g-1
    # angle: criterion
    """The Signoff Comment Schema headings are exactly ok, blocker and ok (the former skipped); no fourth."""
    statuses = [e.status for e in _schema_examples()]
    assert statuses == ["ok", "blocker", "ok"], f"live-surface-tester example statuses: {statuses}"
    assert [e.first for e in _schema_examples()] == ["feedback-id: fb_<date>_<short-hash>"] * 3


# ---------------------------------------------------------------------------
# reachability: the deployed prompts an agent actually loads
# ---------------------------------------------------------------------------

@pytest.mark.shared_layout_reader
def test_corrected_examples_and_definitions_reach_the_deployed_agent_prompts(shared_reference_layout):
    # covers: BO-2000g-1
    # angle: reachability
    """The DEPLOYED signoff skill has the placeholder subsection, the deployed python-coder has the feedback-id line."""
    layout = shared_reference_layout
    skills = deployed_skill_files(layout, "signoff")
    coders = deployed_agent_files(layout, "python-coder")
    assert skills, f"no deployed signoff skill under {layout}"
    assert coders, f"no deployed python-coder prompt under {layout}"
    for skill in skills:
        spellings = placeholder_spellings(skill.read_text(encoding="utf-8").splitlines())
        assert {"fb_<date>_<short-hash>", "<fb_id>", "fb_YYYY-MM-DD_XXXXXXXX"} <= set(spellings), skill
    for coder in coders:
        lines = coder.read_text(encoding="utf-8").splitlines()
        example = locate(lines, "python-coder", "red_baseline_results:", 0, str(coder))
        assert example.first and example.first.startswith("feedback-id:"), f"{coder}: first body line {example.first!r}"
