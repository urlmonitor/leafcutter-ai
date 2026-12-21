"""
BO-2000g-3 -- the template lint: every Comments-heading example in the agent and skill
templates must open its body with an approved ``feedback-id:`` line.

The lint IS this unit test (it runs in the ordinary pytest suite). Its enumeration and verdict
logic is ``_bo_2000g_3_support``; the tests below pin it on synthetic trees under tmp_path and
then run it over the real ``templates/`` tree.

Red at baseline: ``test_lint_passes_on_the_real_trees_and_never_passes_vacuously`` and
``test_templates_with_fb_date_hash_or_fb_id_spellings_do_not_fail``. The templates still hold
the known violators (python-coder red-baseline, test-writer skip, commit audit entry, signoff
section 6.2), and the signoff skill does not yet define the placeholder list, the mark or the
(not-a-signoff) subsection, so the lint reports each as missing. The other tests exercise the
checker's own behaviour and are green: they need none of the template changes.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _bo_2000g_3_support as lint_mod  # noqa: E402
from _bo_2000g_3_fixtures import (  # noqa: E402
    HEADING,
    MARK,
    NOTE_LINE,
    PLACEHOLDERS,
    REAL_ID,
    example_block,
    failure_for,
    line_of,
    make_tree,
    vocabulary_text,
)
from _bo_2000g_3_frozen import NAMED_EXAMPLES  # noqa: E402

REPO_ROOT = lint_mod.REPO_ROOT
TEMPLATES = lint_mod.TEMPLATES
_NOTE_VALUE = "(not-a-signoff)"


def _skill(name: str) -> str:
    return f"skills/{name}/SKILL.md"


def test_recogniser_finds_digit_placeholder_indented_and_fenced_headings(tmp_path: Path) -> None:
    # covers: BO-2000g-3
    # angle: criterion
    """Digit, YYYY-MM-DD HH:MM and <today> <time> headings, indented or not, fenced or not, with any
    status value, are examined; a heading quoted mid-sentence is not; counts are reported."""
    ok = [NOTE_LINE, "body"]
    files = {
        _skill("digits"): example_block("### 2026-05-08 14:30 — python-coder (status: ok)", ok),
        _skill("placeholder"): example_block("### YYYY-MM-DD HH:MM — commit (status: ok)", ok, fence=False),
        _skill("listed"): "1. step\n" + example_block("### YYYY-MM-DD HH:MM — test-writer (status: ok)", ok, indent="   "),
        _skill("pseudo"): example_block("### <today> <time> — ticket-supervisor (status: skipped)", ok, indent=" " * 13),
        _skill("quoted"): "the heading must be exactly `### YYYY-MM-DD HH:MM — <your-name> (status: ok)` in prose\n",
        _skill("marked"): f"{MARK}\n### YYYY-MM-DD HH:MM — <agent-name> (status: ok|blocker)\n",
    }
    root = make_tree(tmp_path, files)

    result = lint_mod.lint(root)

    assert result["examined"] == 5, f"examined must count the five headings and not the quotation: {result}"
    assert result["exempted"] == 1
    assert result["failures"] == [], [lint_mod.format_failure(f) for f in result["failures"]]


def test_lint_and_commit_hook_agree_on_concrete_date_headings() -> None:
    # covers: BO-2000g-3
    # angle: criterion
    """The hook's _HEADING_RE is imported from its file path, and on concrete unindented samples the lint and
    the hook agree. The one documented difference is indentation: the hook allows none, the lint allows any."""
    hook = lint_mod.load_hook_heading_pattern()
    lint_re = lint_mod.heading_pattern()
    assert hook.pattern[1:] in lint_re.pattern, "the lint must embed the hook's own pattern, not a retyped copy"

    heading = "### 2026-05-08 14:30 — python-coder (status: ok)"
    agreed = [
        (heading, True),
        ("### 2026-12-31 23:59 — a-b (status: skipped)", True),
        ("### 2026-05-08 14:30 - python-coder (status: ok)", False),  # hyphen, not em-dash
        ("### 2026-5-8 14:30 — python-coder (status: ok)", False),  # date shape
        ("## 2026-05-08 14:30 — python-coder (status: ok)", False),  # two hashes
        ("###  2026-05-08 14:30 — python-coder (status: ok)", False),  # two spaces
        ("see ### 2026-05-08 14:30 — python-coder (status: ok)", False),  # mid-sentence
    ]
    for line, expected in agreed:
        assert (hook.match(line) is not None) == expected, f"hook disagrees with the sample {line!r}"
        assert (lint_re.match(line) is not None) == expected, f"lint disagrees with the hook on {line!r}"

    # Documented differences: indentation, and the placeholder date / time spellings.
    for line in ("   " + heading, "\t" + heading):
        assert hook.match(line) is None and lint_re.match(line) is not None
    for line in ("### YYYY-MM-DD HH:MM — x (status: ok)", "### <today> <time> — x (status: ok)"):
        assert hook.match(line) is None and lint_re.match(line) is not None


def test_example_passes_only_when_first_body_line_is_an_approved_feedback_id(tmp_path: Path) -> None:
    # covers: BO-2000g-3
    # angle: discrimination
    """Each case is its own file. Only the line directly under the heading, being feedback-id: with an approved
    value, passes; a lint that looks anywhere in the example, or in the hook's two-line window, is caught."""
    cases: list[tuple[str, list[str], bool]] = [
        ("no_line", [], False),
        ("blank_first", ["", f"feedback-id: {REAL_ID}"], False),
        ("empty_value", ["feedback-id:"], False),
        ("tbd", ["feedback-id: TBD"], False),
        ("none", ["feedback-id: none"], False),
        ("prose", ["Implemented the parser. Tests green."], False),
        ("one_line_down", ["completion_manifest:", f"feedback-id: {REAL_ID}"], False),
        ("real_id", [f"feedback-id: {REAL_ID}", "completion_manifest:"], True),
        ("placeholder", ["feedback-id: <fb_id>", "prose"], True),
        ("bare_fallback", ["feedback-id: (submit-failed)"], True),
        ("reasoned_fallback", ["feedback-id: (submit-failed:facility-unavailable:complete)"], True),
        ("note", [f"feedback-id: {_NOTE_VALUE}"], True),
    ]
    files = {_skill(name): example_block(HEADING, body) for name, body, _ in cases}
    result = lint_mod.lint(make_tree(tmp_path, files))

    assert result["vocabulary_missing"] == []
    for name, _body, should_pass in cases:
        failed = failure_for(result, f"templates/{_skill(name)}", 2) is not None
        assert failed != should_pass, f"case {name!r}: expected {'pass' if should_pass else 'fail'}, lint said otherwise"
    assert result["examined"] == len(cases)


def test_concrete_id_shape_is_exact(tmp_path: Path) -> None:
    # covers: BO-2000g-3
    # angle: criterion
    """fb_<date>_<8 lowercase hex> passes; uppercase hex, 7 or 9 hex characters, a bad or missing date, a missing
    prefix, non-hex characters and trailing text all fail."""
    vocab = lint_mod.read_vocabulary(make_tree(tmp_path))
    assert vocab.missing == []
    assert lint_mod.value_is_approved(vocab, REAL_ID)
    bad = [
        "fb_2026-05-08_AA112233", "fb_2026-05-08_aa11223", "fb_2026-05-08_aa1122334", "fb__aa112233",
        "fb_2026-5-08_aa112233", "2026-05-08_aa112233", "fb_2026-05-08_zz112233", f"{REAL_ID} extra", f" {REAL_ID}x",
    ]
    for value in bad:
        assert not lint_mod.value_is_approved(vocab, value), f"{value!r} must not be accepted as a concrete id"


def test_placeholder_spellings_are_read_from_the_signoff_skill(tmp_path: Path) -> None:
    # covers: BO-2000g-3
    # angle: discrimination
    """The accepted spellings are the code spans of the skill's placeholder subsection: one added to the copy is
    accepted, one removed is rejected, an unlisted <anything> is rejected, and a skill without the subsection
    makes the lint report it missing and accept no placeholder (no built-in list)."""
    base = lint_mod.read_vocabulary(make_tree(tmp_path / "base"))
    assert set(base.placeholders) == set(PLACEHOLDERS)
    for spelling in PLACEHOLDERS:
        assert lint_mod.value_is_approved(base, spelling)
    for unlisted in ("<anything>", "<fb-id>", "fb_<id>", "<new_id>"):
        assert not lint_mod.value_is_approved(base, unlisted)

    added = lint_mod.read_vocabulary(make_tree(tmp_path / "added", vocabulary=vocabulary_text((*PLACEHOLDERS, "<new_id>"))))
    assert lint_mod.value_is_approved(added, "<new_id>")

    removed = lint_mod.read_vocabulary(make_tree(tmp_path / "removed", vocabulary=vocabulary_text(("<fb_id>",))))
    assert not lint_mod.value_is_approved(removed, "fb_<date>_<short-hash>")
    assert lint_mod.value_is_approved(removed, "<fb_id>")

    absent_root = make_tree(tmp_path / "absent", {_skill("x"): example_block(HEADING, ["feedback-id: <fb_id>"])},
                            vocabulary=vocabulary_text(drop=("placeholders",)))
    result = lint_mod.lint(absent_root)
    assert any("placeholder" in problem for problem in result["vocabulary_missing"]), result["vocabulary_missing"]
    assert failure_for(result, f"templates/{_skill('x')}", 2) is not None, "<fb_id> must not be accepted from a built-in list"


def test_fallback_form_comes_from_vocabulary_file_or_transition_rule(tmp_path: Path) -> None:
    # covers: BO-2000g-3
    # angle: discrimination
    """submit_failure_reasons.json exists, so the transition branch is moot: the patterns and reason ids are READ
    from it. Editing the file changes the verdict; an absent, unparseable or pattern-less file is reported missing and
    nothing is accepted from a built-in value."""
    real = json.loads((TEMPLATES / lint_mod.REASONS_REL).read_text(encoding="utf-8"))
    vocab = lint_mod.read_vocabulary(make_tree(tmp_path / "real"))
    assert vocab.missing == []
    accepted = ["(submit-failed)", "(submit-failed:writer-not-allowed:complete)", "(submit-failed:written-uncited:-)"]
    for value in accepted:
        assert lint_mod.value_is_approved(vocab, value), value
    for value in ("(skipped)", "(anything)", "(submit-failed:)", "(submit-failed:not-a-reason:complete)", "submit-failed"):
        assert not lint_mod.value_is_approved(vocab, value), f"{value!r} must not be accepted as the fallback"

    edited = json.loads(json.dumps(real))
    edited["patterns"]["legacy_bare"] = r"^\(never-matches\)$"
    edited["reasons"] = [r for r in edited["reasons"] if r["id"] != "writer-not-allowed"]
    changed = lint_mod.read_vocabulary(make_tree(tmp_path / "edited", reasons=json.dumps(edited)))
    assert not lint_mod.value_is_approved(changed, "(submit-failed)"), "the bare form is accepted only through the file's legacy pattern"
    assert not lint_mod.value_is_approved(changed, "(submit-failed:writer-not-allowed:complete)")
    assert lint_mod.value_is_approved(changed, "(submit-failed:written-uncited:complete)")

    for label, text in (("unparseable", "{ not json"), ("pattern_less", json.dumps({"reasons": real["reasons"]}))):
        broken = lint_mod.read_vocabulary(make_tree(tmp_path / label, reasons=text))
        assert any("submit_failure_reasons.json" in problem for problem in broken.missing), (label, broken.missing)
        assert not lint_mod.value_is_approved(broken, "(submit-failed)"), f"{label}: no built-in fallback"
        assert not lint_mod.value_is_approved(broken, REAL_ID), f"{label}: no built-in id shape"

    gone_root = make_tree(tmp_path / "gone")
    (gone_root / lint_mod.REASONS_REL).unlink()
    assert any("submit_failure_reasons.json" in p for p in lint_mod.read_vocabulary(gone_root).missing)


def test_not_a_signoff_is_accepted_exactly_and_variants_fail(tmp_path: Path) -> None:
    # covers: BO-2000g-3
    # angle: criterion
    """feedback-id: (not-a-signoff) passes; close variants fail. The value is read from its subsection (a different
    value there is the accepted one) and the lint reports the subsection missing when it is absent."""
    vocab = lint_mod.read_vocabulary(make_tree(tmp_path / "base"))
    assert vocab.note_value == _NOTE_VALUE
    assert lint_mod.first_line_is_approved(vocab, NOTE_LINE)
    for variant in ("(not a signoff)", "not-a-signoff", "(Not-A-Signoff)", "(not-a-signoff) trailing text", "(not-a-signoff"):
        assert not lint_mod.first_line_is_approved(vocab, f"feedback-id: {variant}"), variant

    other = lint_mod.read_vocabulary(make_tree(tmp_path / "other", vocabulary=vocabulary_text(note_line="feedback-id: (note-only)")))
    assert lint_mod.first_line_is_approved(other, "feedback-id: (note-only)")
    assert not lint_mod.first_line_is_approved(other, NOTE_LINE), "the value is read from the subsection, never hard-coded"

    missing = lint_mod.read_vocabulary(make_tree(tmp_path / "missing", vocabulary=vocabulary_text(drop=("note",))))
    assert any("not-a-signoff" in problem for problem in missing.missing)
    assert not lint_mod.first_line_is_approved(missing, NOTE_LINE)


def test_failures_name_file_heading_line_and_found_text_and_all_are_reported(tmp_path: Path) -> None:
    # covers: BO-2000g-3
    # angle: criterion
    """Empty value, TBD, none and a blank first line in one file: every failure is returned in one run with the
    repo-relative POSIX file, the 1-based heading line and the first body line as found (null when blank)."""
    blocks = [["feedback-id:"], ["feedback-id: TBD"], ["feedback-id: none"], ["", f"feedback-id: {REAL_ID}"]]
    text = "\n".join(example_block(HEADING, body) for body in blocks)
    root = make_tree(tmp_path, {_skill("many"): text})

    result = lint_mod.lint(root)

    heading_lines = [n for n, line in enumerate(text.splitlines(), start=1) if line == HEADING]
    assert len(heading_lines) == 4
    assert [f["heading_line"] for f in result["failures"]] == heading_lines
    assert {f["file"] for f in result["failures"]} == {f"templates/{_skill('many')}"}
    assert [f["first_body_line"] for f in result["failures"]] == ["feedback-id:", "feedback-id: TBD", "feedback-id: none", None]
    reports = [lint_mod.format_failure(f) for f in result["failures"]]
    assert all(f"templates/{_skill('many')}:{n}" in rep for rep, n in zip(reports, heading_lines, strict=True))
    assert "'feedback-id: TBD'" in reports[1] and "blank" in reports[3]


def test_pre_correction_text_of_the_four_named_examples_fails_and_is_named(tmp_path: Path) -> None:
    # covers: BO-2000g-3
    # angle: discrimination
    """A frozen copy of the 2026-11-16 pre-correction python-coder, test-writer, commit and signoff 6.2 pr-reviewer
    examples is written into a tree and run through the same lint function as the live run: each is named by file
    and heading line."""
    files = {rel: text for rel, text, _ in NAMED_EXAMPLES if not rel.startswith("skills/signoff")}
    signoff_extra = next(text for rel, text, _ in NAMED_EXAMPLES if rel.startswith("skills/signoff"))
    root = make_tree(tmp_path, files, signoff_extra=signoff_extra)

    result = lint_mod.lint(root)

    assert result["vocabulary_missing"] == []
    for rel, _text, heading in NAMED_EXAMPLES:
        written = (root / rel).read_text(encoding="utf-8")
        failure = failure_for(result, f"templates/{rel}", line_of(written, heading))
        assert failure is not None, f"the pre-correction example {heading!r} in {rel} was not named"


def test_a_new_skill_file_is_found_by_walking_the_tree_and_fails_by_name(tmp_path: Path) -> None:
    # covers: BO-2000g-3
    # angle: criterion
    """A skill file added to a copy of the tree is found by the walk and named with its heading line; the real
    templates/skills/ is never written."""
    real_skills = TEMPLATES / "skills"
    before = sorted(p.name for p in real_skills.iterdir())
    text = f"{HEADING}\nImplemented the parser. Tests green.\n"
    root = make_tree(tmp_path, {_skill("brand-new"): text})

    result = lint_mod.lint(root)

    failure = failure_for(result, f"templates/{_skill('brand-new')}", 1)
    assert failure is not None and failure["first_body_line"] == "Implemented the parser. Tests green."
    assert sorted(p.name for p in real_skills.iterdir()) == before and "brand-new" not in before


def test_inserting_not_a_signoff_under_the_same_heading_makes_the_file_pass(tmp_path: Path) -> None:
    # covers: BO-2000g-3
    # angle: criterion
    """The same synthetic file with feedback-id: (not-a-signoff) directly under the heading passes with no other
    failure for that file: the earlier failure came from the missing line alone."""
    broken = make_tree(tmp_path / "broken", {_skill("brand-new"): f"{HEADING}\nImplemented the parser. Tests green.\n"})
    fixed = make_tree(tmp_path / "fixed", {_skill("brand-new"): f"{HEADING}\n{NOTE_LINE}\nImplemented the parser. Tests green.\n"})

    assert len(lint_mod.lint(broken)["failures"]) == 1
    result = lint_mod.lint(fixed)
    assert result["failures"] == [] and result["examined"] == 1


def test_lint_passes_on_the_real_trees_and_never_passes_vacuously(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # covers: BO-2000g-3
    # angle: discrimination
    """The lint walks the real templates/agents and templates/skills freshly and finds no failure. It fails (raises)
    on zero examples, a missing tree or an undecodable file, finishes under 5 s and spawns no subprocess.
    RED until BO-2000g-1 and BO-2000g-2 land."""
    no_examples = make_tree(tmp_path / "zero", {_skill("prose"): "no heading here\n"})
    with pytest.raises(lint_mod.LintError, match="no Comments-heading example"):
        lint_mod.lint(no_examples)
    for tree in ("agents", "skills"):
        partial = make_tree(tmp_path / f"no_{tree}", {_skill("x"): example_block(HEADING, [NOTE_LINE])})
        (partial / tree).rename(partial / f"{tree}_gone")
        with pytest.raises(lint_mod.LintError, match="tree missing"):
            lint_mod.lint(partial)
    undecodable = make_tree(tmp_path / "bytes", {_skill("x"): example_block(HEADING, [NOTE_LINE])})
    (undecodable / "agents" / "bad.md").write_bytes(b"\xff\xfe\x00 not utf-8 \x80")
    with pytest.raises(lint_mod.LintError, match="UTF-8"):
        lint_mod.lint(undecodable)

    spawned: list[str] = []

    def _record_spawn(*args: Any, **_kwargs: Any) -> None:
        spawned.append(repr(args))
        message = "the lint must spawn no subprocess"
        raise AssertionError(message)

    with monkeypatch.context() as patched:
        patched.setattr(subprocess, "run", _record_spawn)
        patched.setattr(subprocess, "Popen", _record_spawn)
        started = time.perf_counter()
        result = lint_mod.lint(TEMPLATES)
        elapsed = time.perf_counter() - started
    assert spawned == []

    assert elapsed < 5, f"the lint took {elapsed:.1f}s"
    assert result["examined"] > 0
    problems = [*(f"MISSING DEFINITION: {m}" for m in result["vocabulary_missing"]),
                *(lint_mod.format_failure(f) for f in result["failures"])]
    assert not problems, "the templates still fail the lint:\n  " + "\n  ".join(problems)


def test_templates_with_fb_date_hash_or_fb_id_spellings_do_not_fail() -> None:
    # covers: BO-2000g-3
    # angle: criterion
    """The documentation-verifier, live-surface-tester, user-surface-smoker (fb_<date>_<short-hash>) and
    write-c4-diagram (<fb_id>) examples produce no failure in the lint of the real trees, asserted per named file,
    so a lint that accepts only one spelling fails here. RED until the signoff skill lists the spellings."""
    result = lint_mod.lint(TEMPLATES)
    named = {
        "templates/agents/documentation-verifier.md", "templates/agents/live-surface-tester.md",
        "templates/agents/user-surface-smoker.md", "templates/skills/write-c4-diagram/SKILL.md",
    }
    assert result["vocabulary_missing"] == [], f"cannot accept the documented spellings: {result['vocabulary_missing']}"
    hits = [lint_mod.format_failure(f) for f in result["failures"] if f["file"] in named]
    assert hits == [], "templates that already comply fail the lint:\n  " + "\n  ".join(hits)


def test_lint_tests_are_collected_by_pytest_with_the_repo_configuration() -> None:
    # covers: BO-2000g-3
    # angle: reachability
    """A fresh pytest --collect-only from the repo root (pytest.ini applies, strict markers on) collects this
    file's lint tests, so the lint runs in the ordinary suite. It does not execute them."""
    target = "unit_tests/prompt_assembly/test_bo_2000g_3.py"
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", target],
        cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=120, check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    for name in ("test_lint_passes_on_the_real_trees_and_never_passes_vacuously",
                 "test_pre_correction_text_of_the_four_named_examples_fails_and_is_named"):
        assert f"{target}::{name}" in done.stdout, done.stdout
