"""
BO-2000g-4 -- each corrected comment example, written as the template gives it, passes the real
commit-time feedback-id check.

A real proof: the scratch repository's pre-commit hook is the DEPLOYED check-feedback-id stanza taken
from the shared reference layout, and every example BO-2000g-3's enumeration returns is committed
through it by a real ``git commit``. The shared layout is only read (no build.py of its own); the
whole proof runs once per module and the tests below read different facts from that one run.

Red at baseline: ``test_every_examined_example_commits_through_the_real_hook`` (the pre-correction
examples carry no feedback-id line in first position, so the hook refuses them),
``test_committed_feedback_ids_are_template_text_or_submission_output_never_typed`` and
``test_proven_count_equals_examined_minus_exempted_and_is_not_zero`` (the placeholder list does not
exist yet, so no id can be filled from a run and the proven count falls short), and
``test_committed_entries_are_read_back_from_the_scratch_history`` (no id came from a run).
Green at baseline: the refused-twin reach test, the no-bypass test, the fails-not-skips test and the
manifest-entry reachability test: they exercise the harness and the hook, not the templates.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _bo_2000g_3_support as lint_mod  # noqa: E402
from _bo_2000g_3_fixtures import REAL_ID, example_block, make_tree  # noqa: E402
from _bo_2000g_4_cases import Proof, run_proof  # noqa: E402
from _bo_2000g_4_support import (  # noqa: E402
    HOOK_SCRIPT,
    STRIPPED_ENV,
    Layout,
    LayoutError,
    Submitter,
    create,
    hook_passed,
    locate_layout,
)
from scripts.suite_performance.pytest_shared_reference_layout import get_or_produce_shared_layout  # noqa: E402

TEMPLATES = lint_mod.TEMPLATES
RUN_BUDGET_SECONDS = 60
_BYPASS_TOKEN = "[NO-FEEDBACK-CHECK]"


@pytest.fixture(scope="module")
def layout() -> Layout:
    """The one shared deployed layout (read only); a missing layout fails the proof, it never skips."""
    return locate_layout(get_or_produce_shared_layout())


@pytest.fixture(scope="module")
def proof(layout: Layout, tmp_path_factory: pytest.TempPathFactory) -> Proof:
    """Commit every examined, non-exempt example of the real templates through the deployed hook, once."""
    base = tmp_path_factory.mktemp("bo2000g4_proof")
    (base / "repo").mkdir()
    (base / "sub").mkdir()
    return run_proof(create(base / "repo", layout), TEMPLATES, Submitter(base / "sub", layout))


@pytest.mark.shared_layout_reader
def test_every_examined_example_commits_through_the_real_hook(proof: Proof) -> None:
    # covers: BO-2000g-4
    # angle: criterion
    """Each example the lint examines and does not exempt is appended exactly as the template gives it (only
    placeholders filled), staged and committed once; every commit succeeds with the hook having run and Passed.
    The whole proof stays under 60 s. RED until the templates open every example with an approved id line."""
    unproven = [
        f"{r.case.file}:{r.case.heading_line}: refused or the hook never Passed (exit {r.positive['exit_code']}): "
        f"{r.positive['hook_output'].strip()[:240]!r}"
        for r in proof.records if not r.proven
    ]
    assert proof.records, "the enumeration returned no example"
    assert not proof.vocabulary_missing, f"placeholders cannot be filled: {proof.vocabulary_missing}"
    assert not unproven, f"{len(unproven)} of {len(proof.records)} examples do not pass the real hook:\n  " + "\n  ".join(unproven)
    assert proof.seconds < RUN_BUDGET_SECONDS, f"the proof took {proof.seconds:.1f}s (budget {RUN_BUDGET_SECONDS}s)"


@pytest.mark.shared_layout_reader
def test_the_same_entry_without_its_feedback_id_line_is_refused_for_every_example(proof: Proof) -> None:
    # covers: BO-2000g-4
    # angle: discrimination
    """For every example the harness also commits the same filled entry with its feedback-id line removed; each
    commit is refused, names the heading in the hook output and leaves HEAD unchanged. A heading the hook does not
    recognise fails by file and heading line, with live-surface-tester and the write-c4-diagram <agent-name> entry
    among the cases proven to be reached."""
    unreached = [
        f"{r.case.file}:{r.case.heading_line}: the hook did not refuse the entry without its id line "
        f"(exit {r.negative['exit_code']}, committed={r.negative['committed']}): {r.negative['hook_output'].strip()[:200]!r}"
        for r in proof.records if not r.refused and r.case.blocker is None
    ]
    assert proof.records
    assert not unreached, "the hook never reached these headings:\n  " + "\n  ".join(unreached)
    files = {r.case.file for r in proof.records}
    assert "templates/agents/live-surface-tester.md" in files, "the live-surface-tester examples must be in the population"
    assert "templates/skills/write-c4-diagram/SKILL.md" in files, "the write-c4-diagram <agent-name> example must be in the population"


@pytest.mark.shared_layout_reader
def test_no_bypass_in_command_environment_or_history(proof: Proof) -> None:
    # covers: BO-2000g-4
    # angle: discrimination
    """Every commit is made without --no-verify, with SKIP, PRE_COMMIT_ALLOW_NO_CONFIG, GIT_COMMIT_MSG and any
    hooks-path override removed from the env dict actually passed; no commit message in the scratch history (the
    initial commit included) holds [NO-FEEDBACK-CHECK]; no repo-level core.hooksPath is set; COMMIT_EDITMSG is
    never hand-written."""
    repo = proof.repo
    for name in STRIPPED_ENV:
        assert name not in repo.env, f"{name} is still in the environment given to git"
    assert not [k for k in repo.env if k.startswith("GIT_") and k not in {"GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM"}]
    assert not [k for k in repo.env if k.startswith("PRE_COMMIT") and k != "PRE_COMMIT_HOME"]

    commits = [c for c in repo.commands if c[:2] == ["git", "commit"]]
    reached = [r for r in proof.records if r.case.blocker is None]
    assert len(commits) >= 2 * len(reached) + 1, "every example, its twin and the initial ticket are real git commits"
    for argv in commits:
        assert "--no-verify" not in argv and "-n" not in argv, f"a commit bypassed the hooks: {argv}"
        assert "-F" not in argv and "--file" not in argv, f"a commit message came from a hand-written file: {argv}"
    assert _BYPASS_TOKEN not in repo.history_messages(), "a commit message holds the bypass token"
    assert repo.git("config", "--get", "core.hooksPath").returncode == 1, "a hooks-path override is set"
    editmsg = (repo.root / ".git" / "COMMIT_EDITMSG").read_text(encoding="utf-8")
    assert _BYPASS_TOKEN not in editmsg
    assert (repo.root / ".git" / "hooks" / "pre-commit").is_file(), "the hook is not installed"


def _id_lines_in_commit_order(records: list, committed: list[str]) -> list[str]:
    """The line under each proven record's heading in the committed ticket ("" when not committed).

    Filled headings repeat (same agent, status and minute), so the entries are found by walking the
    ticket in commit order, never by the first occurrence of a heading's text.
    """
    lines, cursor = [], 0
    for rec in records:
        at = committed.index(rec.case.heading, cursor) if rec.proven and rec.case.heading in committed[cursor:] else None
        lines.append(committed[at + 1] if at is not None and at + 1 < len(committed) else "")
        cursor = at + 1 if at is not None else cursor
    return lines


@pytest.mark.shared_layout_reader
def test_committed_feedback_ids_are_template_text_or_submission_output_never_typed(proof: Proof) -> None:
    # covers: BO-2000g-4
    # angle: discrimination
    """Each placeholder was filled with the stdout of a real run of the deployed submit_feedback.py (declared sink and
    TMPDIR inside tmp_path), or, when that run failed, with the fallback built from the run's own output. Concrete ids
    and (not-a-signoff) are committed exactly as written. The source of every committed value is asserted by reading
    the committed ticket back. RED until the signoff skill lists the placeholder spellings."""
    assert not proof.vocabulary_missing, f"the placeholder list is read from the signoff skill, which lacks it: {proof.vocabulary_missing}"
    vocab = lint_mod.read_vocabulary(TEMPLATES)
    real_id = vocab.real_id
    assert real_id is not None
    committed = proof.repo.committed_ticket().splitlines()
    templates = {(e["file"], e["heading_line"]): e["body"][0] for e in lint_mod.enumerate_examples(TEMPLATES) if e["body"]}
    problems = []
    reached = [r for r in proof.records if r.case.blocker is None]
    for rec, line in zip(reached, _id_lines_in_commit_order(reached, committed), strict=True):
        source = rec.case.id_source
        where = f"{rec.case.file}:{rec.case.heading_line}"
        if source["kind"] == "template":
            if line != templates.get((rec.case.file, rec.case.heading_line)):
                problems.append(f"{where}: a template-text value was changed: {line!r}")
        elif source["kind"] == "run_output":
            run = source["run"]
            if run.returncode != 0 or line != f"{lint_mod.ID_PREFIX} {run.stdout.strip()}" or not real_id.fullmatch(run.stdout.strip()):
                problems.append(f"{where}: the committed id is not the run's printed id: {line!r} vs {run.stdout!r}")
        elif source["run"].returncode == 0:
            problems.append(f"{where}: a fallback was committed although the submission run succeeded: {line!r}")
        if any(f"{lint_mod.ID_PREFIX} {spelling}" == line for spelling in vocab.placeholders):
            problems.append(f"{where}: a placeholder spelling was committed verbatim: {line!r}")
    assert not problems, "\n  ".join(["committed ids that were not template text or submission output:", *problems])
    assert any(r.case.id_source["kind"] == "run_output" for r in proof.records), "no id was ever filled from a real run"


@pytest.mark.shared_layout_reader
def test_proven_count_equals_examined_minus_exempted_and_is_not_zero(proof: Proof, layout: Layout, tmp_path: Path) -> None:
    # covers: BO-2000g-4
    # angle: discrimination
    """The proof calls the BO-2000g-3 enumeration in the same run: the number of commits proven equals examined minus
    exempted and is above zero. A second case runs the same proof code over tmp trees that differ by one conforming
    example and sees exactly one more proven case, with no change to the proof. No list or count is held here."""
    lint = lint_mod.lint(TEMPLATES)
    expected = lint["examined"] - lint["exempted"]
    assert len(proof.records) == expected > 0, f"the proof enumerated {len(proof.records)}, the lint examined-exempted {expected}"
    assert proof.proven_count == expected, f"{expected - proof.proven_count} of {expected} examples are not proven"

    ok = [lint_mod.ID_PREFIX + " (not-a-signoff)", "note"]
    first = {"skills/a/SKILL.md": example_block("### 2026-05-08 14:30 — python-coder (status: ok)", ok)}
    placeholder = example_block("### YYYY-MM-DD HH:MM — commit (status: ok)", ["feedback-id: <fb_id>", "note"])
    counts = []
    for label, files in (("base", first), ("plus_one", {**first, "skills/b/SKILL.md": placeholder})):
        root = make_tree(tmp_path / label, files)
        (tmp_path / label / "repo").mkdir()
        (tmp_path / label / "sub").mkdir()
        small = run_proof(create(tmp_path / label / "repo", layout), root, Submitter(tmp_path / label / "sub", layout))
        synthetic = lint_mod.lint(root)
        assert small.proven_count == len(small.records) == synthetic["examined"] - synthetic["exempted"], small.problems()
        counts.append(small.proven_count)
    assert counts[1] == counts[0] + 1 and counts[0] > 0


@pytest.mark.shared_layout_reader
def test_proof_fails_rather_than_skips_when_layout_hook_or_submit_script_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # covers: BO-2000g-4
    # angle: criterion
    """Against an empty or broken-symlink layout, a layout without the deployed check-feedback-id hook and one without
    the deployed submit_feedback.py, the harness raises LayoutError and never calls pytest.skip."""
    def _skipped(*_a: object, **_k: object) -> None:
        message = "the proof must fail, never skip"
        raise AssertionError(message)

    monkeypatch.setattr(pytest, "skip", _skipped)
    monkeypatch.setattr(pytest, "importorskip", _skipped)
    empty = tmp_path / "empty"
    empty.mkdir()
    broken = tmp_path / "broken"
    broken.symlink_to(tmp_path / "nowhere")
    no_hook = tmp_path / "no_hook"
    (no_hook / ".leafcutter" / "scripts" / "commit_guardian").mkdir(parents=True)
    (no_hook / ".leafcutter" / "scripts" / "commit_guardian" / "run_hook.py").write_text("", encoding="utf-8")
    no_submit = tmp_path / "no_submit"
    guardian = no_submit / ".leafcutter" / "scripts" / "commit_guardian"
    guardian.mkdir(parents=True)
    (guardian / "run_hook.py").write_text("", encoding="utf-8")
    (guardian / HOOK_SCRIPT).write_text("", encoding="utf-8")

    for label, path, needle in (("empty", empty, "missing or empty"), ("broken", broken, "missing or empty"),
                                ("no_hook", no_hook, HOOK_SCRIPT), ("no_submit", no_submit, "submit_feedback.py")):
        with pytest.raises(LayoutError, match=re.escape(needle)):
            locate_layout(path)
        with pytest.raises(LayoutError):
            create(tmp_path / f"repo_{label}", path)


@pytest.mark.shared_layout_reader
def test_git_commit_runs_the_deployed_hook_through_the_manifest_entry(layout: Layout, tmp_path: Path) -> None:
    # covers: BO-2000g-4
    # angle: reachability
    """A real git commit in the scratch repo, with the hook installed from the layout's check-feedback-id manifest
    stanza (run_hook.py running check_feedback_id.py, pass_filenames false, pre-commit stage, ^tickets/.*\\.md$), is
    refused when a new heading has no feedback-id line and accepted when it has one. The hook is not called as a
    function."""
    stanza = layout.stanza
    assert "run_hook.py" in stanza["entry"] and stanza["entry"].split()[-1].endswith(HOOK_SCRIPT)
    assert stanza["pass_filenames"] is False and stanza["files"] == r"^tickets/.*\.md$" and "pre-commit" in stanza["stages"]

    repo = create(tmp_path, layout)
    heading = "### 2026-11-17 10:00 — python-coder (status: ok)"
    refused = repo.append_and_commit([heading, "red_baseline_results:"], "heading without an id")
    accepted = repo.append_and_commit([heading, f"feedback-id: {REAL_ID}", "red_baseline_results:"], "heading with an id")

    marker = "[check-feedback-id] BLOCK"
    assert marker in (layout.hook_dir / HOOK_SCRIPT).read_text(encoding="utf-8"), "the BLOCK line comes from the deployed hook itself"
    assert not refused["committed"] and marker in refused["hook_output"] and heading in refused["hook_output"]
    assert refused["head_before"] == refused["head_after"]
    assert accepted["committed"] and hook_passed(accepted["hook_output"], stanza)


@pytest.mark.shared_layout_reader
def test_committed_entries_are_read_back_from_the_scratch_history(proof: Proof) -> None:
    # covers: BO-2000g-4
    # angle: real_artifact
    """After the run, git show HEAD:<ticket> and git log in the scratch repo are read back: each proven example is
    committed once, as one commit of its own, directly followed by its feedback-id line, and the sink written by the
    real submit_feedback.py runs holds every id that was committed from run output."""
    repo = proof.repo
    committed = repo.committed_ticket().splitlines()
    subjects = repo.git("log", "--format=%s").stdout.splitlines()
    problems = []
    for index, rec in enumerate(proof.records):
        if not rec.proven:
            continue
        block = rec.case.entry[:2]
        at = [i for i in range(len(committed) - 1) if committed[i:i + len(block)] == block]
        if not at:
            problems.append(f"{rec.case.file}:{rec.case.heading_line}: heading and id line not found together in HEAD's ticket")
        if subjects.count(f"proof example {index}") != 1:
            problems.append(f"{rec.case.file}:{rec.case.heading_line}: not exactly one commit of its own")
    assert not problems, "\n  ".join(["the scratch history does not show the proven examples:", *problems])

    run_ids = [r.case.id_source["value"] for r in proof.records if r.case.id_source["kind"] == "run_output"]
    assert run_ids, "no id was ever committed from a real submission run"
    sink_text = proof.submissions[0].sink.read_text(encoding="utf-8")
    assert [i for i in run_ids if i not in sink_text] == [], "an id committed from run output is absent from the declared sink"
