"""
MODULE: unit_tests/commit_guardian/test_check_ac_dangling_refs_routes.py
GOAL: ACS-100a-6 - the dangling-reference rule holds on the routes around a plain commit:
    a merge commit, a deletion-only commit run by pre-commit, and the recipes of the two AC
    store CI jobs.
BUSINESS CONTEXT: A check that is skipped on deletions, blind to a merge's combined store,
    or silent in CI would let a missing reference reach main.
ARCHITECTURE: Real branches and `git merge --no-commit`, a real `pre-commit run` over a
    config built from the manifest entry in commit_guardian.json (no build.py), and the git
    steps of ci.yml; helpers in _acs_100a_6_support.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from unit_tests.commit_guardian import _acs_100a_6_support as S

X, Y, R = "ZZ-100a-4", "ZZ-100a-5", "ZZ-100a-2"
GAP = "ZZ-900a-1"
HOOK_ID = "check-ac-dangling-refs"
MANIFEST = S.REPO_ROOT / "templates" / "scripts" / "commit_guardian" / "commit_guardian.json"

MERGES = {
    "ours_deletes_incoming_references": [(S.rel(R), "depends_on", X)],
    "ours_references_incoming_deletes": [(S.rel(R), "depends_on", X)],
    "incoming_already_carries_a_gap": [],
    "our_earlier_commit_holds_a_gap": [],
    "gap_record_changed_in_the_merge": [(S.rel(R), "depends_on", GAP)],
}


def _add_reference(repo: Path) -> None:
    S.write(repo, R, depends_on=[X])


def _delete_target(repo: Path) -> None:
    S.git(repo, "rm", "-q", S.rel(X))


def _add_gap(repo: Path) -> None:
    S.write(repo, R, depends_on=[GAP])


def _unrelated(repo: Path) -> None:
    S.write(repo, "ZZ-100a-9")


@pytest.mark.parametrize("case", list(MERGES))
def test_merge_is_judged_on_the_combined_store_against_every_parent(
    tmp_path: Path, case: str
) -> None:
    # covers: ACS-100a-6
    # angle: seam
    """The merge result is judged; 'before' is any parent, 'edited' differs from every parent."""
    ours_change, incoming_change = {
        "ours_deletes_incoming_references": (_delete_target, _add_reference),
        "ours_references_incoming_deletes": (_add_reference, _delete_target),
        "incoming_already_carries_a_gap": (_unrelated, _add_gap),
        "our_earlier_commit_holds_a_gap": (_add_gap, _unrelated),
        "gap_record_changed_in_the_merge": (_add_gap, _unrelated),
    }[case]
    repo = S.new_repo(tmp_path)
    S.write(repo, X)
    S.write(repo, Y)
    S.commit(repo, "base")
    S.git(repo, "checkout", "-q", "-b", "incoming")
    incoming_change(repo)
    S.commit(repo, "incoming")
    S.git(repo, "checkout", "-q", "-b", "ours", "main")
    ours_change(repo)
    S.commit(repo, "ours, made without hooks")
    S.git(repo, "merge", "--no-commit", "--no-ff", "-q", "incoming")
    assert (repo / ".git" / "MERGE_HEAD").exists(), "fixture must be in the middle of a merge"
    if case == "gap_record_changed_in_the_merge":
        S.write(repo, R, depends_on=[GAP], title="Changed while merging")
        S.git(repo, "add", "-A")
    result = S.run_hook(repo)
    if MERGES[case]:
        S.assert_refused(result, MERGES[case])
    else:
        S.assert_passed(result)


def _pre_commit_config() -> str:
    """Return a .pre-commit-config.yaml built from the real manifest entry."""
    hooks = json.loads(MANIFEST.read_text(encoding="utf-8"))["hooks_manifest"]["hooks"]
    matches = [h for h in hooks if h["id"] == HOOK_ID]
    assert len(matches) == 1, f"commit_guardian.json has {len(matches)} entries with id {HOOK_ID}"
    keys = ("id", "name", "language", "stages", "pass_filenames", "always_run", "files")
    hook = {key: matches[0][key] for key in keys if key in matches[0]}
    scripts = (S.REPO_ROOT / "templates" / "scripts").as_posix()
    hook["entry"] = " ".join(
        shlex.quote(token.replace("{{config.output_root}}/scripts", scripts))
        for token in matches[0]["entry"].split()
    )
    return yaml.safe_dump({"repos": [{"repo": "local", "hooks": [hook]}]}, sort_keys=False)


def test_deletion_only_commit_is_refused_through_pre_commit(tmp_path: Path) -> None:
    # covers: ACS-100a-6
    # angle: reachability
    """pre-commit runs the registered hook on a commit that only deletes a record.

    pre-commit strips the leading whitespace of a hook's whole output, so the check must
    print a header line before its first finding, or that line loses its two spaces.
    """
    config = _pre_commit_config()
    repo = S.new_repo(tmp_path)
    (repo / ".pre-commit-config.yaml").write_text(config, encoding="utf-8")
    S.write(repo, X)
    S.write(repo, R, depends_on=[X])
    S.commit(repo)
    S.git(repo, "rm", "-q", S.rel(X))
    environment = S.env()
    environment["PRE_COMMIT_HOME"] = str(tmp_path / "pre-commit-home")
    environment["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), environment["PATH"]])
    result = subprocess.run(
        [sys.executable, "-m", "pre_commit", "run", HOOK_ID, "--color", "never"],
        cwd=repo, env=environment, capture_output=True, text=True, timeout=180, check=False,
    )
    S.assert_refused(result, [(S.rel(R), "depends_on", X)])


def _finding_lines(result: subprocess.CompletedProcess[str]) -> list[str]:
    return sorted(ln for ln in S.output(result).splitlines() if ln.startswith(f"  {S.STORE}/"))


def _pull_request_staging_step() -> str:
    """Return the staging step of ac-store-valid as ci.yml has it, for a base branch main."""
    workflow = yaml.safe_load((S.REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8"))
    runs = [
        step["run"]
        for step in workflow["jobs"]["ac-store-valid"]["steps"]
        if step.get("name", "").startswith("Stage the PR's changes")
    ]
    assert len(runs) == 1, f"expected one staging step, found {len(runs)}"
    return runs[0].replace("${{ github.base_ref }}", "main")


def _run_pull_request_job(root: Path, main_changes_later: str) -> subprocess.CompletedProcess[str]:
    """Make the merge commit, move main on, then run the job's staging step and the hook.

    main has a gap when the pull request's merge commit is made, unless the pull request
    itself is the breaking one (*main_changes_later* is ``pull_request_breaks``).
    """
    origin = S.new_repo(root)
    breaking = main_changes_later == "pull_request_breaks"
    S.write(origin, R, depends_on=[X])
    if breaking:
        S.write(origin, X)
    S.commit(origin, "main")
    S.git(origin, "checkout", "-q", "-b", "feature")
    if breaking:
        S.git(origin, "rm", "-q", S.rel(X))
    else:
        S.write(origin, Y)
    S.commit(origin, "pull request")
    S.git(origin, "checkout", "-q", "-b", "pr-merge", "main")
    S.git(origin, "merge", "-q", "--no-ff", "-m", "merge", "feature")
    merge_commit = S.git(origin, "rev-parse", "HEAD")
    S.git(origin, "checkout", "-q", "main")
    if main_changes_later == "record_restored":
        S.write(origin, X)
        S.commit(origin, "repair: restore the record")
    elif main_changes_later == "reference_dropped":
        S.write(origin, R)
        S.commit(origin, "repair: drop the reference")
    S.git(root, "clone", "-q", str(origin), "job")
    job = root / "job"
    S.git(job, "checkout", "-q", merge_commit)
    subprocess.run(
        ["bash", "-e", "-c", _pull_request_staging_step()],
        cwd=job, env=S.env(), capture_output=True, text=True, timeout=60, check=True,
    )
    return S.run_hook(job)


def test_pull_request_and_push_recipes_report_the_same_lines(tmp_path: Path) -> None:
    # covers: ACS-100a-6
    # angle: deployed
    """The staged change, the pull request recipe and the push recipe print the same lines."""
    expected = [(S.rel(R), "depends_on", X)]
    repo = S.new_repo(tmp_path)
    S.write(repo, X)
    S.write(repo, R, depends_on=[X])
    base = S.commit(repo, "base")
    S.git(repo, "checkout", "-q", "-b", "feature")
    S.git(repo, "rm", "-q", S.rel(X))
    staged = S.run_hook(repo)
    S.assert_refused(staged, expected)
    S.commit(repo, "breaking change, hooks skipped")
    S.write(repo, Y)
    S.commit(repo, "a later unrelated commit")

    # ac-store-valid: the pull request's merge result, staged against its base.
    S.git(repo, "checkout", "-q", "-b", "merged", base)
    S.git(repo, "merge", "-q", "--no-ff", "-m", "merge feature", "feature")
    merged = S.git(repo, "rev-parse", "HEAD")
    S.git(repo, "reset", "-q", "--soft", base)
    pull_request = S.run_hook(repo)
    S.assert_refused(pull_request, expected)
    assert _finding_lines(pull_request) == _finding_lines(staged)

    # ac-store-valid-whole-store: every record staged against an empty base commit.
    S.git(repo, "reset", "-q", "--hard", merged)
    empty_tree = S.git(repo, "hash-object", "-t", "tree", "-w", os.devnull)
    empty_base = S.git(repo, "commit-tree", empty_tree, "-m", "empty base")
    S.git(repo, "reset", "-q", "--soft", empty_base)
    S.git(repo, "reset", "-q")
    S.git(repo, "add", "--", f"{S.STORE}/")
    assert S.git(repo, "diff", "--cached", "--name-only"), "the recipe staged no record"
    whole_store = S.run_hook(repo)
    S.assert_refused(whole_store, expected)
    assert _finding_lines(whole_store) == _finding_lines(staged)

    # The job's own recipe: a repair on main after the merge commit was made refuses nothing.
    for later in ("record_restored", "reference_dropped"):
        S.assert_passed(_run_pull_request_job(tmp_path / later, later))
    S.assert_refused(_run_pull_request_job(tmp_path / "breaks", "pull_request_breaks"), expected)
