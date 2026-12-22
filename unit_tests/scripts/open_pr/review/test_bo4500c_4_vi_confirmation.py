"""
MODULE: unit_tests/scripts/open_pr/review/test_bo4500c_4_vi_confirmation.py
GOAL: BO-4500c-4-vi - "opened" and "reused" are answered only after the step has read the remote branch
    at the workspace's head commit and found the review in a fresh look-up (on the expected base),
    with the number and address taken from that look-up; a review that never shows up within the
    contract's re-reads is failed + step_unconfirmed, on the reuse path too.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the shared open_pr support modules
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_4_support as F  # noqa: E402
import _bo4500c_support as S  # noqa: E402


def _kinds_with_ls_remote(world: S.World) -> list[str]:
    """The recorded calls in order, ls-remote of the branch shown as "remote-branch"."""
    out = []
    for call in world.calls():
        if call["tool"] == "git" and call["argv"][:3] == ["ls-remote", "--heads", "origin"]:
            out.append("remote-branch")
        elif call["kind"] != "other":
            out.append(call["kind"])
    return out


def _never_listed(tmp_path: Path, name: str = "never", **state) -> S.World:
    return F.rich_world(tmp_path, name, created_number=42, unlisted=True, **state)


def _answer_fast(world: S.World, tmp_path: Path, **contract) -> dict:
    return S.run_answer(world, script=F.fast_script(tmp_path, **contract))


def test_confirmation_reads_the_remote_branch_at_the_workspace_head(tmp_path):
    # covers: BO-4500c-4-vi
    # angle: discrimination
    # catches: a step that never reads the remote branch after the creation (or never compares it with the head).
    world = F.rich_world(tmp_path)
    ans = S.run_answer(world)
    assert ans["status"] == "opened", ans
    order = _kinds_with_ls_remote(world)
    assert "remote-branch" in order[order.index("create"):], order  # read again after the creation
    assert T.remote_ref(world) == T.head_sha(world)
    # the creation takes the branch off the remote: only a step that reads it again after creating notices
    gone = F.rich_world(tmp_path, "gone")
    gone.set_state(break_remote=str(gone.bare))
    other = S.run_answer(gone)
    assert (other["status"], other["reason_code"]) == ("failed", "step_unconfirmed"), other


def test_confirmation_looks_the_review_up_again_with_the_expected_base(tmp_path):
    # covers: BO-4500c-4-vi
    # angle: discrimination
    # catches: a step that trusts the creation reply (no second look-up) or accepts a review on another base.
    world = F.rich_world(tmp_path)
    assert S.run_answer(world)["status"] == "opened"
    order = _kinds_with_ls_remote(world)
    assert "list" in order[order.index("create"):], order
    wrong_base = F.rich_world(tmp_path, "base", list_base={"100": "release/2.0"})
    other = _answer_fast(wrong_base, tmp_path)
    assert (other["status"], other["reason_code"]) == ("failed", "step_unconfirmed"), other


def test_answer_number_and_address_come_from_the_lookup_not_the_creation_reply(tmp_path):
    # covers: BO-4500c-4-vi
    # angle: discrimination
    # catches: a step that parses the review number and address out of the creation reply (99) and not the listing (42).
    world = F.rich_world(tmp_path, created_number=42, create_reply_url="https://github.com/octo/demo/pull/99")
    ans = S.run_answer(world)
    assert ans["status"] == "opened", ans
    assert (ans["pr_number"], ans["pr_url"]) == (42, "https://github.com/octo/demo/pull/42"), ans


def test_review_never_listed_within_the_rereads_is_failed_unconfirmed_naming_the_number(tmp_path):
    # covers: BO-4500c-4-vi
    # angle: discrimination
    # catches: a step that gives up after one look-up, reads more often than the contract says, or hides the number.
    world = _never_listed(tmp_path)
    ans = _answer_fast(world, tmp_path, confirmation_attempts=3)
    assert (ans["status"], ans["reason_code"]) == ("failed", "step_unconfirmed"), ans
    assert "42" in ans["reason"], ans
    assert len(T.gh_calls(world, "pr", "list")) == 1 + 3
    silent = _never_listed(tmp_path, "silent", create_reply_url="created")
    reply = _answer_fast(silent, tmp_path, confirmation_attempts=2)
    assert reply["reason_code"] == "step_unconfirmed" and "no review number" in reply["reason"], reply


def test_unconfirmed_review_is_never_answered_opened(tmp_path):
    # covers: BO-4500c-4-vi
    # angle: discrimination
    # catches: a step that answers opened without seeing the review, or one that gives up before the last re-read.
    world = _never_listed(tmp_path)
    ans = _answer_fast(world, tmp_path, confirmation_attempts=3)
    assert ans["status"] != "opened" and ans["pr_number"] is None and ans["pr_url"] is None, ans
    late = F.rich_world(tmp_path, "late", lag=2)
    assert _answer_fast(late, tmp_path, confirmation_attempts=3)["status"] == "opened"  # seen on the third re-read
    too_late = F.rich_world(tmp_path, "toolate", lag=3)
    assert _answer_fast(too_late, tmp_path, confirmation_attempts=3)["status"] == "failed"


def test_remote_branch_absent_or_elsewhere_after_a_push_is_failed_unconfirmed(tmp_path):
    # covers: BO-4500c-4-vi
    # angle: discrimination
    # catches: a step that takes a push that exited 0 for proof the branch is on the remote at its head commit.
    absent = F.rich_world(tmp_path, "absent")
    F.install_lying_git(absent)
    elsewhere = F.rich_world(tmp_path, "elsewhere")
    F.install_lying_git(elsewhere)
    theirs = T.diverge_remote_branch(elsewhere)
    for name, world in (("absent", absent), ("elsewhere", elsewhere)):
        ans = S.run_answer(world)
        assert (ans["status"], ans["reason_code"]) == ("failed", "step_unconfirmed"), (name, ans)
        assert T.creations(world) == [], name
    assert T.remote_ref(elsewhere) == theirs


def test_reuse_path_is_confirmed_the_same_way(tmp_path):
    # covers: BO-4500c-4-vi
    # angle: discrimination
    # catches: a step that answers reused from the first look-up alone, without the remote branch or a still-open review.
    ok = F.rich_world(tmp_path, "ok", existing_prs=[T.review(42)])
    ans = S.run_answer(ok)
    assert (ans["status"], ans["pr_number"]) == ("reused", 42), ans
    order = _kinds_with_ls_remote(ok)
    assert order[order.index("list") + 1:] == ["remote-branch", "list"], order  # confirmed after the first look-up
    elsewhere = F.rich_world(tmp_path, "elsewhere", existing_prs=[T.review(42)])
    F.install_lying_git(elsewhere)
    T.diverge_remote_branch(elsewhere)
    moved = S.run_answer(elsewhere)
    assert (moved["status"], moved["reason_code"]) == ("failed", "step_unconfirmed"), moved
    closed = F.rich_world(tmp_path, "closed", existing_prs=[T.review(42)], close_from_list=2)
    shut = _answer_fast(closed, tmp_path, confirmation_attempts=2)
    assert (shut["status"], shut["reason_code"]) == ("failed", "step_unconfirmed"), shut


def test_open_pr_cli_refuses_to_say_opened_without_a_visible_review_end_to_end(tmp_path):
    # covers: BO-4500c-4-vi
    # angle: reachability
    # catches: a command-line entry that exits 0 with opened when the review cannot be seen.
    world = _never_listed(tmp_path)
    result = world.run(script=F.fast_script(tmp_path, confirmation_attempts=2))
    ans = S.answer_of(result)
    assert result.returncode == 1, (result.stdout, result.stderr)
    assert (ans["status"], ans["reason_code"]) == ("failed", "step_unconfirmed"), ans
    assert ans["pr_number"] is None


def test_reused_review_is_confirmed_by_its_number_not_by_any_review_listed(tmp_path):
    # covers: BO-4500c-4-vi
    # angle: discrimination
    # catches: a reuse confirmation that accepts whichever single review the read-back lists (43) instead of the one it reused (42).
    world = F.rich_world(tmp_path, "renumbered", list_seq=[[F.listed(42)], [F.listed(43)]])
    ans = _answer_fast(world, tmp_path, confirmation_attempts=2)
    assert (ans["status"], ans["reason_code"]) == ("failed", "step_unconfirmed"), ans
    assert "42" in ans["reason"] and ans["pr_number"] is None, ans
    assert T.gh_calls(world, "pr", "create") == []


def test_confirmation_look_ups_are_spaced_as_the_contract_says(tmp_path):
    # covers: BO-4500c-4-vi
    # angle: discrimination
    # catches: a confirmation loop that re-reads at once instead of waiting confirmation_interval_seconds between look-ups.
    def seconds(name: str, interval: float) -> float:
        world = _never_listed(tmp_path, name)
        start = time.monotonic()
        ans = _answer_fast(world, tmp_path, confirmation_attempts=3, confirmation_interval_seconds=interval)
        assert ans["reason_code"] == "step_unconfirmed", ans
        return time.monotonic() - start

    assert seconds("spaced", 1.5) - seconds("unspaced", 0) >= 2.0  # two waits of 1.5 s between three look-ups
