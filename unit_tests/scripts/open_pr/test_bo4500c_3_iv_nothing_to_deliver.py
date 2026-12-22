"""
MODULE: unit_tests/scripts/open_pr/test_bo4500c_3_iv_nothing_to_deliver.py
GOAL: BO-4500c-3-iv - a branch with nothing the base (as the remote holds it) lacks gets no new
    review and the answer is refused + policy_nothing_to_deliver; an existing open review is still
    reused. The judgement uses the remote's base, never a stale local remote-tracking ref.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_support as S  # noqa: E402


def _merged_upstream(tmp_path: Path, name: str = "empty") -> S.World:
    """Trunk repository; the branch was pushed and trunk on the remote has since moved onto it.

    The workspace's own origin/trunk ref is stale (behind the branch), so only a comparison against the
    base as the remote holds it sees that the branch has nothing the base lacks.
    """
    world = T.make_world(tmp_path, name, default=T.TRUNK)
    T.push_branch(world, S.BRANCH)
    T.bare_git(world, "update-ref", f"refs/heads/{T.TRUNK}", T.head_sha(world))
    return world


def test_branch_with_nothing_the_base_lacks_is_refused_nothing_to_deliver(tmp_path):
    # covers: BO-4500c-3-iv
    # angle: discrimination
    world = _merged_upstream(tmp_path)
    ans = S.run_answer(world)
    assert (ans["status"], ans["reason_code"]) == ("refused", "policy_nothing_to_deliver"), ans
    assert S.BRANCH in ans["reason"] and T.TRUNK in ans["reason"], ans
    ahead = T.make_world(tmp_path, "ahead", default=T.TRUNK)
    proceeds = S.run_answer(ahead)
    assert proceeds["status"] == "opened", proceeds
    assert proceeds["base"] == T.TRUNK, proceeds


def test_nothing_to_deliver_creates_no_review(tmp_path):
    # covers: BO-4500c-3-iv
    # angle: criterion
    world = _merged_upstream(tmp_path)
    ans = S.run_answer(world)
    assert ans["reason_code"] == "policy_nothing_to_deliver", ans
    assert T.creations(world) == []
    assert world.state()["created"] == []


def test_existing_review_is_reused_even_when_the_branch_has_nothing_the_base_lacks(tmp_path):
    # covers: BO-4500c-3-iv
    # angle: discrimination
    world = _merged_upstream(tmp_path)
    world.set_state(existing_prs=[T.review(42, base=T.TRUNK)])
    ans = S.run_answer(world)
    assert ans["status"] == "reused", ans
    assert ans["pr_number"] == 42, ans
    assert T.creations(world) == []


def test_open_pr_cli_reports_nothing_to_deliver_end_to_end(tmp_path):
    # covers: BO-4500c-3-iv
    # angle: reachability
    world = _merged_upstream(tmp_path)
    result = world.run()
    ans = S.answer_of(result)
    assert result.returncode == 1, (result.stdout, result.stderr)
    assert (ans["status"], ans["reason_code"]) == ("refused", "policy_nothing_to_deliver"), ans
