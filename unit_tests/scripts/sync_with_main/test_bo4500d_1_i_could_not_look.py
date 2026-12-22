"""
MODULE: unit_tests/scripts/sync_with_main/test_bo4500d_1_i_could_not_look.py
GOAL: BO-4500d-1-i - an audit that inspected nothing (outside a working tree, missing shared line,
    unreadable comparison, zero files with different trees) is refused, never reported as clean.
BUSINESS CONTEXT: KI-CG-20260901: a check run from the wrong place examined nothing and was read as
    a finding; the mirror image reads "looked at nothing" as "all fine". Real repositories, the step
    run as a subprocess, a git wrapper first on PATH for the comparison failures.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _sync_step_support as S  # noqa: E402

LOOK_WORDS = ("missing", "unreadable", "could not", "cannot", "no branch", "not found")


def _parent_with_workspace(tmp_path):
    parent = tmp_path / "ws-parent"
    w = S.World(parent / "feature-x")
    w.seed({"src/b.py": "b1\n"}, "M1")
    return parent, w


def _empty_origin(tmp_path):
    origin = tmp_path / "empty.git"
    S.git(tmp_path, "init", "--bare", "-b", "main", str(origin))
    ws = tmp_path / "ws"
    S.git(tmp_path, "clone", str(origin), str(ws), check=False)
    S.git(ws, "config", "user.name", "Fixture")
    S.git(ws, "config", "user.email", "fixture@example.invalid")
    S.git(ws, "checkout", "-b", "feature/x")
    (ws / "a.txt").write_text("a\n")
    S.git(ws, "add", "-A")
    S.git(ws, "commit", "--no-verify", "-m", "F1")
    hook = ws / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 0\n")
    hook.chmod(0o755)
    return ws


def _run_in(ws, *args, wrapper=None):
    import subprocess

    env = S.base_env({"PATH": wrapper.env()["PATH"]} if wrapper else None)
    proc = subprocess.run([sys.executable, str(S.STEP), "--workspace", str(ws), *args], cwd=str(ws), env=env,
                          capture_output=True, text=True, check=False, timeout=120)
    return S.Run(proc)


def test_workspace_parent_directory_is_refused_as_not_a_working_tree(tmp_path):
    # covers: BO-4500d-1-i
    # angle: reachability
    """Wrong version caught: resolve the workspace from the current directory (here inside a workspace)."""
    parent, w = _parent_with_workspace(tmp_path)
    answer = w.run("--workspace", str(parent), workspace=False, cwd=w.ws)
    assert answer["status"] == "refused" and answer["reason_code"] == "policy_outside_workspace", answer.ans
    assert str(parent) in answer["reason"] and "working tree" in answer["reason"]


def test_outside_workspace_answer_has_null_judged_against_and_audit(tmp_path):
    # covers: BO-4500d-1-i
    # angle: failure
    """The refusal precedes every judgement."""
    parent, w = _parent_with_workspace(tmp_path)
    answer = w.run("--workspace", str(parent), workspace=False, cwd=w.ws)
    assert answer["judged_against"] is None and answer["audit"] is None
    assert answer["status"] not in ("up_to_date", "merged") and answer["status"] == "refused"


def test_no_workspace_option_in_parent_cwd_gives_the_same_refusal(tmp_path):
    # covers: BO-4500d-1-i
    # angle: discrimination
    """Wrong version caught: resolve the parent directory to some enclosing repository."""
    parent, w = _parent_with_workspace(tmp_path)
    answer = w.run(workspace=False, cwd=parent)
    assert answer["status"] == "refused" and answer["reason_code"] == "policy_outside_workspace", answer.ans
    assert str(parent) in answer["reason"]
    assert answer["workspace"] is None


def test_empty_bare_origin_is_refused_for_missing_shared_line(tmp_path):
    # covers: BO-4500d-1-i
    # angle: discrimination
    """Wrong versions caught: a missing shared-line ref read as nothing to merge; a code outside the two."""
    answer = _run_in(_empty_origin(tmp_path))
    assert answer["status"] == "refused", answer.ans
    assert answer["reason_code"] in ("step_shared_line_missing", "step_default_branch_unreadable"), answer.ans
    reason = answer["reason"].lower()
    assert ("shared line" in reason or "default branch" in reason) and any(word in reason for word in LOOK_WORDS), reason


def test_missing_shared_line_is_never_up_to_date(tmp_path):
    # covers: BO-4500d-1-i
    # angle: failure
    """Whichever step_ code git leads to, the answer is neither up_to_date nor merged."""
    answer = _run_in(_empty_origin(tmp_path))
    assert answer["status"] not in ("up_to_date", "merged")
    assert answer["status"] == "refused" and answer["reason_code"].startswith("step_"), answer.ans


def test_unreadable_comparison_is_refused_with_no_merge_commit_left(tmp_path):
    # covers: BO-4500d-1-i
    # angle: discrimination
    """Wrong versions caught: read a comparison failure as no differences."""
    w = S.sc_merged(tmp_path)
    answer = w.run(wrapper=S.Wrapper(tmp_path, S.AUDIT_FAIL))
    assert answer["status"] == "refused" and answer["reason_code"] == "step_audit_unreadable", answer.ans
    assert "comparison" in answer["reason"] and "could not be read" in answer["reason"]


def test_unreadable_comparison_leaves_no_merge_commit(tmp_path):
    # covers: BO-4500d-1-i
    # angle: failure
    """The audit result is known before the commit, so a failed audit leaves the tip untouched."""
    w = S.sc_merged(tmp_path)
    before = w.head()
    answer = w.run(wrapper=S.Wrapper(tmp_path, S.AUDIT_FAIL))
    assert answer["reason_code"] == "step_audit_unreadable", answer.ans
    assert w.head() == before and len(w.parents()) == 1
    assert w.hook_lines() == 0, "no commit was attempted, so no check ran"


def test_clean_merge_reports_three_differing_files_against_judged_tip(tmp_path):
    # covers: BO-4500d-1-i
    # angle: criterion
    """The branch's own three additions are the only differences; a stub with a fixed count fails."""
    w = S.World(tmp_path)
    w.seed({"src/b.py": "b1\n"}, "M1")
    w.commit({"own/one.txt": "1\n", "own/two.txt": "2\n", "own/three.txt": "3\n"}, "F1")
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert answer["audit"]["files_differing"] == 3
    assert answer["audit"]["compared_against"] == answer["judged_against"] == w.tip()


def test_zero_count_with_different_trees_is_refused_as_inspected_nothing(tmp_path):
    # covers: BO-4500d-1-i
    # angle: discrimination
    """Wrong versions caught: report a zero count as clean without comparing the tree ids."""
    w = S.sc_merged(tmp_path)
    answer = w.run(wrapper=S.Wrapper(tmp_path, S.AUDIT_BLANK))
    assert answer["status"] == "refused" and answer["reason_code"] == "step_audit_inspected_nothing", answer.ans
    assert "inspected nothing" in answer["reason"]
    assert len(w.parents()) == 1


def test_zero_count_is_clean_only_when_tree_ids_are_equal(tmp_path):
    # covers: BO-4500d-1-i
    # angle: discrimination
    """Equal trees and zero files is clean; the same blank comparison with different trees is refused on
    the merge path, the up_to_date path and a continuation."""
    equal = S.World(tmp_path / "equal")
    equal.seed({"src/b.py": "b1\n"}, "M1")  # no commit of the branch's own: result tree == tip tree
    answer = equal.run()
    assert answer["status"] == "merged", answer.ans
    assert answer["audit"]["files_differing"] == 0
    assert answer["audit"]["result_tree"] == answer["audit"]["shared_tree"]

    contained = S.World(tmp_path / "contained")
    contained.seed({"src/b.py": "b1\n"}, "M1")
    contained.merge_in()
    clean = contained.run()
    assert clean["status"] == "up_to_date" and clean["audit"]["result_tree"] == clean["audit"]["shared_tree"]

    up_to_date = S.sc_up_to_date(tmp_path / "utd")
    refused = up_to_date.run(wrapper=S.Wrapper(tmp_path, S.AUDIT_BLANK))
    assert refused["reason_code"] == "step_audit_inspected_nothing", refused.ans

    conflict = S.sc_conflict(tmp_path / "cont")
    assert conflict.run()["status"] == "conflict"
    S.resolve_keep_both(conflict)
    on_continuation = conflict.run(wrapper=S.Wrapper(tmp_path, S.AUDIT_BLANK))
    assert on_continuation["status"] == "refused" and on_continuation["reason_code"] == "step_audit_inspected_nothing"
