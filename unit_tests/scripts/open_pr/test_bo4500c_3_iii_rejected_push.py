"""
MODULE: unit_tests/scripts/open_pr/test_bo4500c_3_iii_rejected_push.py
GOAL: BO-4500c-3-iii - a rejected send is never forced or merged around: failed + step_push_rejected
    (non-fast-forward, read from git's own push status) or step_push_failed (anything else), git's
    stderr verbatim in detail, the remote branch as it was, the workspace untouched, no review call.
"""

from __future__ import annotations

import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_support as S  # noqa: E402

_WORKSPACE_CHANGERS = {"merge", "rebase", "reset", "checkout", "switch", "pull", "cherry-pick", "restore", "stash"}


def _diverged(tmp_path: Path) -> tuple[S.World, str]:
    world = T.make_world(tmp_path)
    return world, T.diverge_remote_branch(world)


def test_non_fast_forward_rejection_is_failed_push_rejected_with_git_message(tmp_path):
    # covers: BO-4500c-3-iii
    # angle: criterion
    world, _ = _diverged(tmp_path)
    ans = S.run_answer(world)
    assert ans["status"] == "failed", ans
    assert ans["reason_code"] == "step_push_rejected", ans
    assert "[rejected]" in ans["detail"] and S.BRANCH in ans["detail"], ans
    assert ("non-fast-forward" in ans["detail"]) or ("fetch first" in ans["detail"]), ans


def test_rejected_push_leaves_the_remote_branch_where_it_was(tmp_path):
    # covers: BO-4500c-3-iii
    # angle: criterion
    world, theirs = _diverged(tmp_path)
    before = T.git(world, "ls-remote", str(world.bare), f"refs/heads/{S.BRANCH}").stdout
    ans = S.run_answer(world)
    assert ans["reason_code"] == "step_push_rejected", ans
    after = T.git(world, "ls-remote", str(world.bare), f"refs/heads/{S.BRANCH}").stdout
    assert before == after and after.split()[0] == theirs


def test_rejected_push_makes_no_force_merge_rebase_or_resolution_in_the_workspace(tmp_path):
    # covers: BO-4500c-3-iii
    # angle: criterion
    world, _ = _diverged(tmp_path)
    head = T.head_sha(world)
    status = T.git(world, "status", "--porcelain").stdout
    ans = S.run_answer(world)
    assert ans["reason_code"] == "step_push_rejected", ans
    calls = T.git_calls(world)
    assert [a for a in calls if a and a[0] in _WORKSPACE_CHANGERS] == []
    for argv in calls:
        if argv[:1] == ["push"]:
            assert not any(a in ("--force", "-f") or a.startswith("--force-with-lease") or a.startswith("+")
                           for a in argv), argv
        if argv[:1] == ["fetch"]:
            assert "--update-head-ok" not in argv and not any(a.startswith("+") for a in argv), argv
    assert len([a for a in calls if a[:1] == ["push"]]) == 1
    assert T.head_sha(world) == head
    assert T.git(world, "status", "--porcelain").stdout == status
    assert T.git(world, "symbolic-ref", "--short", "HEAD").stdout.strip() == S.BRANCH


def test_rejected_push_looks_up_and_opens_no_review(tmp_path):
    # covers: BO-4500c-3-iii
    # angle: criterion
    world, _ = _diverged(tmp_path)
    ans = S.run_answer(world)
    assert ans["reason_code"] == "step_push_rejected", ans
    kinds = world.kinds()
    for kind in ("list", "create", "api"):
        assert kind not in kinds, kinds


def test_other_push_failures_are_failed_push_failed_with_git_message(tmp_path):
    # covers: BO-4500c-3-iii
    # angle: criterion
    refused = T.make_world(tmp_path, "refused")
    hook = refused.bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho 'denied by policy xyzzy' >&2\nexit 1\n")
    hook.chmod(hook.stat().st_mode | stat.S_IEXEC)
    ans = S.run_answer(refused)
    assert (ans["status"], ans["reason_code"]) == ("failed", "step_push_failed"), ans
    assert "denied by policy xyzzy" in ans["detail"], ans
    assert "step_push_rejected" != ans["reason_code"]
    unreachable = T.make_world(tmp_path, "unreachable")
    T.git(unreachable, "config", "remote.origin.pushurl", str(tmp_path / "nowhere" / "gone.git"))
    other = S.run_answer(unreachable)
    assert (other["status"], other["reason_code"]) == ("failed", "step_push_failed"), other
    assert "fatal" in other["detail"].lower(), other
    for world in (refused, unreachable):
        kinds = world.kinds()
        for kind in ("list", "create", "api"):
            assert kind not in kinds, kinds


def test_open_pr_cli_reports_a_rejected_push_end_to_end(tmp_path):
    # covers: BO-4500c-3-iii
    # angle: reachability
    world, theirs = _diverged(tmp_path)
    result = world.run()
    ans = S.answer_of(result)
    assert result.returncode == 1, (result.stdout, result.stderr)
    assert (ans["status"], ans["reason_code"]) == ("failed", "step_push_rejected"), ans
    assert T.remote_ref(world) == theirs
