"""
MODULE: unit_tests/scripts/open_pr/test_bo4500c_3_ii_no_branch_no_remote.py
GOAL: BO-4500c-3-ii - a workspace on no branch (detached) or with no remote named origin is refused
    before anything is sent, and before any review look-up or creation.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_support as S  # noqa: E402


def _detach(world: S.World) -> None:
    T.git(world, "checkout", "-q", "--detach")


def test_detached_head_is_refused_policy_detached_head(tmp_path):
    # covers: BO-4500c-3-ii
    # angle: discrimination
    world = T.make_world(tmp_path)
    _detach(world)
    ans = S.run_answer(world)
    assert (ans["status"], ans["reason_code"]) == ("refused", "policy_detached_head"), ans
    assert "no branch" in ans["reason"].lower(), ans
    T.git(world, "checkout", "-q", S.BRANCH)
    contrast = S.run_answer(world)
    assert contrast["status"] == "opened", contrast


def test_detached_head_sends_nothing_and_opens_no_review(tmp_path):
    # covers: BO-4500c-3-ii
    # angle: discrimination
    world = T.make_world(tmp_path)
    _detach(world)
    refs_before = world.origin_refs()
    ans = S.run_answer(world)
    assert ans["reason_code"] == "policy_detached_head", ans
    T.assert_nothing_sent_no_review(world, refs_before)


def _drop_origin(world: S.World, how: str) -> None:
    if how == "none":
        T.git(world, "remote", "remove", "origin")
    else:
        T.git(world, "remote", "rename", "origin", "upstream")


@pytest.mark.parametrize("how", ["none", "only_upstream"])
def test_missing_origin_is_refused_policy_no_remote_naming_origin(tmp_path, how):
    # covers: BO-4500c-3-ii
    # angle: discrimination
    world = T.make_world(tmp_path)
    _drop_origin(world, how)
    ans = S.run_answer(world)
    assert (ans["status"], ans["reason_code"]) == ("refused", "policy_no_remote"), ans
    assert "origin" in ans["reason"], ans
    assert "push" not in world.kinds()


@pytest.mark.parametrize("how", ["none", "only_upstream"])
def test_missing_origin_makes_no_review_gh_call(tmp_path, how):
    # covers: BO-4500c-3-ii
    # angle: criterion
    world = T.make_world(tmp_path)
    _drop_origin(world, how)
    ans = S.run_answer(world)
    assert ans["reason_code"] == "policy_no_remote", ans
    kinds = world.kinds()
    for kind in ("list", "create", "api"):
        assert kind not in kinds, kinds


def test_open_pr_cli_refuses_a_detached_workspace_end_to_end(tmp_path):
    # covers: BO-4500c-3-ii
    # angle: reachability
    world = T.make_world(tmp_path)
    _detach(world)
    result = world.run()
    ans = S.answer_of(result)
    assert result.returncode == 1, (result.stdout, result.stderr)
    assert (ans["status"], ans["reason_code"]) == ("refused", "policy_detached_head"), ans
    plain = tmp_path / "plain"
    plain.mkdir()
    other = S.answer_of(world.run(workspace=plain))
    assert (other["status"], other["reason_code"]) == ("refused", "policy_workspace_invalid"), other
    assert str(plain) in other["reason"], other
