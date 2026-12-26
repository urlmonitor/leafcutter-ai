"""
MODULE: unit_tests/commit_guardian/test_check_ac_dangling_refs.py
GOAL: ACS-100a-6 - check_ac_dangling_refs.py refuses a staged change that leaves a
    depends_on or expects_from reference without its record, lets allowed changes pass, and
    reports could_not_check when it cannot read the store.
BUSINESS CONTEXT: PR #1611 reached main with four references to records that did not exist.
ARCHITECTURE: Each test builds a temporary git repository and runs the real script as a
    subprocess; helpers in _acs_100a_6_support. Merge, pre-commit and CI recipe routes are
    in test_check_ac_dangling_refs_routes.py.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from knowledge.projection.validation import _required_references
from unit_tests.commit_guardian import _acs_100a_6_support as S

A, B, C, X, Y = "ZZ-100a-1", "ZZ-100a-2", "ZZ-100a-3", "ZZ-100a-4", "ZZ-100a-5"
GAP, GONE = "ZZ-900a-1", "ZZ-900a-2"
REGISTRY = f"{S.STORE}/index.yaml"


def _add_registry(repo: Path) -> None:
    """Copy the real component registry, which has no id, into *repo* verbatim."""
    (repo / S.STORE).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(S.REPO_ROOT / REGISTRY, repo / REGISTRY)


def test_editing_or_orphaning_is_refused_while_an_old_gap_elsewhere_is_not(tmp_path: Path) -> None:
    # covers: ACS-100a-6
    # angle: discrimination
    """An edited record with an old gap is refused; an untouched one is not listed."""
    edited = S.new_repo(tmp_path / "edited")
    S.write(edited, A, depends_on=[GAP])
    S.commit(edited)
    S.write(edited, A, depends_on=[GAP], title="A new title")
    S.git(edited, "add", "-A")
    S.assert_refused(S.run_hook(edited), [(S.rel(A), "depends_on", GAP)])

    orphaned = S.new_repo(tmp_path / "orphaned")
    S.write(orphaned, A, depends_on=[GAP])
    S.write(orphaned, X)
    S.write(orphaned, B, depends_on=[X])
    S.commit(orphaned)
    S.git(orphaned, "rm", "-q", S.rel(X))
    S.assert_refused(S.run_hook(orphaned), [(S.rel(B), "depends_on", X)])

    # Deleting an unreadable record that others reference is still refused.
    broken = S.new_repo(tmp_path / "broken")
    S.write(broken, B, depends_on=[X])
    (broken / S.rel(X)).write_bytes(f"id: {X}\ndepends_on: [{GAP}\n".encode())
    S.commit(broken)
    S.git(broken, "rm", "-q", S.rel(X))
    S.assert_refused(S.run_hook(broken), [(S.rel(B), "depends_on", X)])


@pytest.mark.parametrize(
    "shape",
    [
        "added_depends_on",
        "expects_from_mapping",
        "expects_from_list",
        "depends_on_written_as_complex_key",
    ],
)
def test_added_or_edited_reference_to_a_missing_record_names_id_field_and_file(
    tmp_path: Path, shape: str
) -> None:
    # covers: ACS-100a-6
    # angle: criterion
    """Each reference shape yields one line with the file, the field and the missing id."""
    repo = S.new_repo(tmp_path)
    S.write(repo, X)
    if shape != "added_depends_on":
        S.write(repo, A)
    S.commit(repo)
    field = "expects_from"
    if shape == "added_depends_on":
        field = "depends_on"
        S.write(repo, A, depends_on=[X, GAP])
        S.git(repo, "add", "-A")
        S.write(repo, GAP)  # untracked: must not count as the missing record
    elif shape == "expects_from_mapping":
        S.write(repo, A, expects_from=S.expects(GAP))
        S.git(repo, "add", "-A")
    elif shape == "depends_on_written_as_complex_key":
        field = "depends_on"
        # A key between id and ``?`` keeps the reference out of every cut-out block.
        text = f"id: {A}\ntitle: t\n? depends_on\n: [{GAP}]\n"
        assert yaml.safe_load(text)["depends_on"] == [GAP]
        (repo / S.rel(A)).write_bytes(text.encode())
        S.git(repo, "add", "-A")
    else:
        S.write(repo, A, expects_from=[S.expects(X), S.expects(GAP)])
        S.git(repo, "add", "-A")
    S.assert_refused(S.run_hook(repo), [(S.rel(A), field, GAP)])


@pytest.mark.parametrize("change", ["deleted", "id_changed_in_place", "moved_and_id_changed"])
def test_delete_or_id_change_names_every_untouched_referencing_record(
    tmp_path: Path, change: str
) -> None:
    # covers: ACS-100a-6
    # angle: boundary
    """Every untouched record that still references the vanished id gets its own line."""
    repo = S.new_repo(tmp_path)
    S.write(repo, X)
    S.write(repo, B, depends_on=[X])
    as_list = change == "id_changed_in_place"  # C holds one mapping, or a list naming X last
    S.write(repo, C, expects_from=[S.expects(A), S.expects(X)] if as_list else S.expects(X))
    # A inherits its reference; untouched, so only its three fields are read.
    merged = f"id: {A}\nshared: &shared\n  depends_on:\n  - {X}\n<<: *shared\n"
    assert yaml.safe_load(merged)["depends_on"] == [X]
    (repo / S.rel(A)).write_bytes(merged.encode())
    S.commit(repo)
    if change == "deleted":
        S.git(repo, "rm", "-q", S.rel(X))
    elif change == "id_changed_in_place":
        S.write(repo, Y, path=S.rel(X), title=f"Fixture record {X}")
    else:
        S.git(repo, "mv", S.rel(X), S.rel(Y))
        S.write(repo, Y, title=f"Fixture record {X}")
    S.git(repo, "add", "-A")
    if change == "moved_and_id_changed":
        status = S.git(repo, "diff", "--cached", "--name-status", "-M")
        assert status.startswith("R"), f"fixture must be seen by git as a rename: {status}"
    S.assert_refused(
        S.run_hook(repo),
        [(S.rel(A), "depends_on", X), (S.rel(B), "depends_on", X), (S.rel(C), "expects_from", X)],
    )


ALLOWED = [
    "deleted_and_all_references_removed_or_repointed",
    "id_changed_and_references_repointed",
    "file_moved_same_id",
    "record_with_old_gap_moved_unchanged",
    "unrelated_record_edited",
    "no_ac_store",
    "broken_record_repaired_beside_an_old_gap",
]


@pytest.mark.parametrize("change", ALLOWED)
def test_allowed_changes_pass(tmp_path: Path, change: str) -> None:
    # covers: ACS-100a-6
    # angle: criterion
    """Allowed changes exit 0 in a store that also holds one old, untouched gap."""
    repo = S.new_repo(tmp_path)
    if change == "no_ac_store":
        (repo / "readme.txt").write_text("one\n", encoding="utf-8")
        S.commit(repo)
        (repo / "readme.txt").write_text("two\n", encoding="utf-8")
        S.git(repo, "add", "-A")
        S.assert_passed(S.run_hook(repo))
        return
    _add_registry(repo)
    S.write(repo, A, depends_on=[GAP])  # the old gap
    S.write(repo, X)
    S.write(repo, Y)
    S.write(repo, B, depends_on=[X])
    S.write(repo, C, expects_from=S.expects(X))
    S.commit(repo)
    moved = f"{S.STORE}/ac-store/ZZ-200-moved"
    (repo / moved).mkdir(parents=True)
    if change == "deleted_and_all_references_removed_or_repointed":
        S.git(repo, "rm", "-q", S.rel(X))
        S.write(repo, B, depends_on=[Y])
        S.write(repo, C)
    elif change == "id_changed_and_references_repointed":
        S.git(repo, "rm", "-q", S.rel(X))
        S.write(repo, GONE)
        S.write(repo, B, depends_on=[GONE])
        S.write(repo, C, expects_from=S.expects(GONE))
    elif change == "file_moved_same_id":
        S.git(repo, "mv", S.rel(X), f"{moved}/{X}.yaml")
    elif change == "record_with_old_gap_moved_unchanged":
        S.git(repo, "mv", S.rel(A), f"{moved}/{A}.yaml")
    elif change == "broken_record_repaired_beside_an_old_gap":
        (repo / S.rel(Y)).write_bytes(f"id: {Y}\ndepends_on: [{X}\n".encode())
        S.commit(repo, "an unreadable record got in")
        S.write(repo, Y, depends_on=[X])
    else:
        S.write(repo, Y, title="An unrelated edit")
    S.git(repo, "add", "-A")
    S.assert_passed(S.run_hook(repo))


def test_depends_on_verdict_matches_knowledge_projection(tmp_path: Path) -> None:
    # covers: ACS-100a-6
    # angle: seam
    """The hook and the knowledge projection name the same missing depends_on references."""
    repo = S.new_repo(tmp_path)
    S.git(repo, "commit", "-q", "--allow-empty", "-m", "empty base")
    active, superseded, nested, renamed = "ZZ-110a-1", "ZZ-110a-2", "ZZ-110a-3", "ZZ-110a-4"
    _add_registry(repo)
    S.write(repo, active)
    S.write(repo, superseded, status="superseded", superseded_by=active)
    S.write(repo, nested, path=f"{S.FOLDER}/deeper/still/{nested}.yaml")
    S.write(repo, renamed, path=f"{S.FOLDER}/another-name.yaml")
    S.write(repo, A, depends_on=[active, superseded, nested, renamed, GAP])
    S.write(repo, B, depends_on=[GONE, active])
    S.git(repo, "add", "-A")

    records = {}
    for path in sorted((repo / S.STORE).rglob("*.yaml")):
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(value, dict) and "id" in value:
            records[value["id"]] = value
    projected = set()
    for line in _required_references(records):
        words = line.split()  # "missing required reference <id> from <id>"
        projected.add((words[-1], words[-3]))
    assert projected == {(A, GAP), (B, GONE)}

    result = S.run_hook(repo)
    S.assert_refused(result, [(S.rel(A), "depends_on", GAP), (S.rel(B), "depends_on", GONE)])
    by_path = {S.rel(A): A, S.rel(B): B}
    reported = {
        (by_path[path], missing)
        for path, message in S.findings(S.output(result))
        for missing in (active, superseded, nested, renamed, GAP, GONE)
        if S.names(message, missing)
    }
    assert reported == projected


# Added records that are broken outside, or around, the three fields the check cuts out.
BROKEN_YAML = {
    "colon_in_title": f"id: {A}\ntitle: a: b\ndepends_on: [{X}]\n",
    "open_quote_in_title": f'id: {A}\ntitle: "abc\ndepends_on: [{X}]\n',
    "indented_depends_on": f"id: {A}\ntitle: t\n depends_on: [{GAP}]\n",
}


@pytest.mark.parametrize(
    "fault",
    ["unterminated_list", "no_id", "corrupt_index", "unchanged_record_with_open_quote", *BROKEN_YAML],
)
def test_unreadable_record_or_failing_git_reports_could_not_check(
    tmp_path: Path, fault: str
) -> None:
    # covers: ACS-100a-6
    # angle: failure
    """A store or index that cannot be read is reported, never passed."""
    repo = S.new_repo(tmp_path)
    S.write(repo, X)
    S.commit(repo)
    cause = S.rel(A)
    if fault == "unterminated_list":
        S.write(repo, A, depends_on=[X])
        full = repo / cause
        text = full.read_text(encoding="utf-8")
        broken = text.replace(f"depends_on:\n- {X}\n", f"depends_on: [{X}\n")
        assert broken != text, "fixture did not produce the unterminated list"
        full.write_bytes(broken.encode("utf-8"))
        S.git(repo, "add", "-A")
    elif fault == "unchanged_record_with_open_quote":
        text = f"id: {A}\nexpects_from:\n  ac_id: {X}\n  contract: 'never closed\n"
        (repo / cause).write_bytes(text.encode())
        S.commit(repo, "an unreadable record got in")
        S.write(repo, X, title="An unrelated edit")
        S.git(repo, "add", "-A")
    elif fault in BROKEN_YAML:
        with pytest.raises(yaml.YAMLError):
            yaml.safe_load(BROKEN_YAML[fault])
        (repo / cause).write_bytes(BROKEN_YAML[fault].encode())
        S.git(repo, "add", "-A")
    elif fault == "no_id":
        S.write(repo, None, path=cause)
        S.git(repo, "add", "-A")
    else:
        (repo / ".git" / "index").write_bytes(b"not a git index" * 8)
        cause = "index"
    result = S.run_hook(repo)
    text = S.output(result)
    assert result.returncode != 0, f"passed although it could not check:\n{text}"
    assert "RESULT: could_not_check" in result.stdout.splitlines(), (
        f"no could_not_check line, exit {result.returncode}:\n{text}"
    )
    assert cause in text, f"the cause ({cause}) is not named:\n{text}"

    # The push job's report over this output must not call the store clean.
    reporter = S.REPO_ROOT / "scripts" / "ac_store" / "whole_store_report.py"
    report = subprocess.run(
        [sys.executable, str(reporter)],
        input=result.stdout, env=S.env(), capture_output=True, text=True, timeout=60, check=True,
    ).stdout
    assert "passes every guardrail rule" not in report, report
    assert "nothing was verified" in report and "check-ac-dangling-refs" in report, report


@pytest.mark.parametrize("ending", ["not_run", "traceback"])
def test_report_calls_a_hook_without_a_verdict_not_verified(ending: str) -> None:
    # covers: ACS-100a-6
    # angle: failure
    """A hook that did not run or crashed is never reported as a clean store."""
    lines = {
        "not_run": ["RESULT: not_run checker=check-ac-dangling-refs reason=disabled"],
        "traceback": ["- hook id: check-ac-dangling-refs", "- exit code: 1", "Traceback (most recent call last):"],
    }[ending]
    reporter = S.REPO_ROOT / "scripts" / "ac_store" / "whole_store_report.py"
    report = subprocess.run(
        [sys.executable, str(reporter)],
        input="\n".join(lines), env=S.env(), capture_output=True, text=True, timeout=60, check=True,
    ).stdout
    assert "passes every guardrail rule" not in report, report
    assert "nothing was verified" in report and "check-ac-dangling-refs" in report, report
