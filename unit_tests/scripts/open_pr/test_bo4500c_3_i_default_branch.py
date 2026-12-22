"""
MODULE: unit_tests/scripts/open_pr/test_bo4500c_3_i_default_branch.py
GOAL: BO-4500c-3-i - the default branch is the one the repository reports now (the remote's own
    symbolic HEAD), never a stale local origin/HEAD record, never an assumed main; an unanswered
    query is failed + step_default_branch_unreadable; a base equal to the head is refused.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_support as S  # noqa: E402


def _stale_world(tmp_path: Path) -> S.World:
    """Remote default is trunk now; the clone's own record still says main."""
    world = T.make_world(tmp_path, default=T.TRUNK)
    T.stale_local_record(world, "main")
    return world


def _unanswered_world(tmp_path: Path, how: str) -> S.World:
    """No local origin/HEAD record and a remote that cannot say what its default branch is."""
    world = T.make_world(tmp_path)
    assert T.local_record(world) == ""
    if how == "unreachable":
        world.break_origin()
    else:  # a detached remote HEAD has no symref to report: a garbled reply for the symref query
        sha = T.bare_git(world, "rev-parse", "refs/heads/main").stdout.strip()
        T.bare_git(world, "update-ref", "--no-deref", "HEAD", sha)
    return world


def test_stale_local_record_does_not_let_the_renamed_default_branch_through(tmp_path):
    # covers: BO-4500c-3-i
    # angle: discrimination
    world = _stale_world(tmp_path)
    world.checkout(T.TRUNK)
    before = T.local_record(world)
    assert before == "refs/remotes/origin/main"
    ans = S.run_answer(world)
    assert ans["status"] == "refused", ans
    assert ans["reason_code"] == "policy_protected_branch", ans
    assert T.TRUNK in ans["reason"], ans
    assert T.local_record(world) == before


def test_base_comes_from_the_remote_answer_not_the_stale_local_record(tmp_path):
    # covers: BO-4500c-3-i
    # angle: discrimination
    world = _stale_world(tmp_path)
    ans = S.run_answer(world)
    assert ans["status"] == "opened", ans
    assert ans["base"] == T.TRUNK, ans
    bases = [T.option_value(a, "--base", "-B") for a in T.gh_calls(world, "pr", "create")]
    assert bases == [T.TRUNK], bases
    assert T.local_record(world) == "refs/remotes/origin/main"


@pytest.mark.parametrize("how", ["unreachable", "garbled"])
def test_unanswered_default_branch_query_is_failed_default_branch_unreadable(tmp_path, how):
    # covers: BO-4500c-3-i
    # angle: discrimination
    world = _unanswered_world(tmp_path, how)
    ans = S.run_answer(world)
    assert ans["status"] == "failed", ans
    assert ans["reason_code"] == "step_default_branch_unreadable", ans
    assert ans["detail"] and "git" in ans["detail"], ans
    if how == "unreachable":
        assert "fatal" in ans["detail"].lower(), ans


@pytest.mark.parametrize("how", ["unreachable", "garbled"])
def test_unreadable_default_branch_assumes_no_main_and_sends_nothing(tmp_path, how):
    # covers: BO-4500c-3-i
    # angle: discrimination
    world = _unanswered_world(tmp_path, how)
    refs_before = world.origin_refs()
    ans = S.run_answer(world)
    assert ans["reason_code"] == "step_default_branch_unreadable", ans
    assert ans["base"] != "main", ans
    assert [T.option_value(a, "--base", "-B") for a in T.gh_calls(world, "pr", "create")] == []
    T.assert_nothing_sent_no_review(world, refs_before)


def test_base_equal_to_head_is_refused_policy_base_is_head(tmp_path):
    # covers: BO-4500c-3-i
    # angle: discrimination
    world = T.make_world(tmp_path)
    ans = S.run_answer(world, extra=["--base", S.BRANCH])
    assert (ans["status"], ans["reason_code"]) == ("refused", "policy_base_is_head"), ans
    contrast = S.run_answer(world, extra=["--base", "main"])
    assert contrast["status"] == "opened", contrast


def test_base_is_head_refusal_precedes_any_review_lookup(tmp_path):
    # covers: BO-4500c-3-i
    # angle: discrimination
    world = T.make_world(tmp_path)
    refs_before = world.origin_refs()
    ans = S.run_answer(world, extra=["--base", S.BRANCH])
    assert ans["reason_code"] == "policy_base_is_head", ans
    T.assert_nothing_sent_no_review(world, refs_before)


def test_open_pr_cli_asks_the_remote_for_its_default_branch_end_to_end(tmp_path):
    # covers: BO-4500c-3-i
    # angle: reachability
    world = _stale_world(tmp_path)
    world.checkout(T.TRUNK)
    result = world.run()
    ans = S.answer_of(result)
    assert result.returncode == 1, (result.stdout, result.stderr)
    assert (ans["status"], ans["reason_code"]) == ("refused", "policy_protected_branch"), ans
    assert T.TRUNK in ans["reason"], ans
