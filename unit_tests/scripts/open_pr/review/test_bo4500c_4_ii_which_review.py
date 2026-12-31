"""
MODULE: unit_tests/scripts/open_pr/review/test_bo4500c_4_ii_which_review.py
GOAL: BO-4500c-4-ii - the step reuses only an OPEN review of THIS repository whose head is the branch:
    never a merged or closed one, never a fork's; among several it takes the one on the base it would
    use (else it is ambiguous and creates nothing); and when its creation loses a race it looks again
    and reuses the winner instead of failing or opening a second review.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the shared open_pr support modules
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_4_support as F  # noqa: E402
import _bo4500c_support as S  # noqa: E402

RACE_TEXT = ('a pull request for branch "feature/bo-9999-demo" into branch "main" already exists:\n'
             "https://github.com/octo/demo/pull/44\n")


def _stale(number: int, state: str) -> dict:
    return {**T.review(number), "state": state}


def _two(tmp_path: Path, name: str, bases: tuple[str, str], **state) -> S.World:
    reviews = [T.review(42, base=bases[0]), T.review(43, base=bases[1])]
    return F.rich_world(tmp_path, name, default="trunk", existing_prs=reviews, **state)


def _race(tmp_path: Path) -> S.World:
    return F.rich_world(tmp_path, "race", create_error=RACE_TEXT, race_pr=T.review(44))


def test_merged_review_is_not_reused_and_a_new_one_is_opened(tmp_path):
    # covers: BO-4500c-4-ii
    # angle: discrimination
    # catches: a step that reuses any review it finds for the head, whatever its state (here: merged 17).
    world = F.rich_world(tmp_path, existing_prs=[_stale(17, "MERGED")])
    ans = S.run_answer(world)
    assert ans["status"] == "opened", ans
    assert ans["pr_number"] != 17, ans
    assert len(world.state()["created"]) == 1


def test_merged_review_is_never_answered_reused(tmp_path):
    # covers: BO-4500c-4-ii
    # angle: discrimination
    # catches: a step that asks for reviews of every state, or trusts a listing that still shows merged / closed ones.
    for i, (state, ignore) in enumerate((("MERGED", False), ("CLOSED", False), ("MERGED", True), ("CLOSED", True))):
        world = F.rich_world(tmp_path, f"w{i}", existing_prs=[_stale(17, state)], ignore_state=ignore)
        ans = S.run_answer(world)
        assert ans["status"] == "opened" and ans["pr_number"] != 17, (state, ignore, ans)
        for call in T.gh_calls(world, "pr", "list"):
            assert T.option_value(call, "--state", "-s") == "open", call


def test_fork_review_with_the_same_branch_name_is_not_reused(tmp_path):
    # covers: BO-4500c-4-ii
    # angle: discrimination
    # catches: a step that looks a review up by branch name alone and reuses another owner's fork review (51).
    fork = {**T.review(51), "isCrossRepository": True}
    world = F.rich_world(tmp_path, existing_prs=[fork])
    ans = S.run_answer(world)
    assert ans["status"] == "opened", ans
    assert ans["pr_number"] != 51, ans
    assert len(T.creations(world)) == 1


def test_the_review_whose_base_matches_is_chosen_among_two_open_reviews(tmp_path):
    # covers: BO-4500c-4-ii
    # angle: discrimination
    # catches: a step that takes the first (or the last) listed review, or fails on two, instead of the one on its base.
    for reverse in (False, True):
        world = _two(tmp_path, f"rev{reverse}", ("trunk", "release/2.0"), reverse_list=reverse)
        ans = S.run_answer(world)
        assert (ans["status"], ans["pr_number"], ans["base"]) == ("reused", 42, "trunk"), (reverse, ans)
        assert T.creations(world) == []


def test_zero_or_two_base_matches_are_failed_probe_ambiguous_naming_both(tmp_path):
    # covers: BO-4500c-4-ii
    # angle: discrimination
    # catches: a step that guesses between reviews when none, or both, sit on its base, or that creates a third.
    cases = {"neither": ("develop", "release/2.0"), "both": ("trunk", "trunk")}
    for name, bases in cases.items():
        world = _two(tmp_path, name, bases)
        ans = S.run_answer(world)
        assert (ans["status"], ans["reason_code"]) == ("failed", "step_probe_ambiguous"), (name, ans)
        assert "42" in ans["reason"] and "43" in ans["reason"], ans
        assert T.creations(world) == [] and world.state()["created"] == []


def test_failed_creation_after_a_race_looks_again_and_reuses_review_44(tmp_path):
    # covers: BO-4500c-4-ii
    # angle: discrimination
    # catches: a step that reports the lost race as a failure (or as step_create_failed) instead of looking again.
    world = _race(tmp_path)
    ans = S.run_answer(world)
    assert (ans["status"], ans["pr_number"]) == ("reused", 44), ans
    assert ans["pr_url"] == "https://github.com/octo/demo/pull/44", ans
    assert len(T.gh_calls(world, "pr", "list")) >= 3  # first look-up, the look again, the confirmation


def test_race_is_neither_failed_nor_opened_and_creates_no_second_review(tmp_path):
    # covers: BO-4500c-4-ii
    # angle: discrimination
    # catches: a step that, after losing the race, retries the creation (a second review) or answers opened/failed.
    world = _race(tmp_path)
    ans = S.run_answer(world)
    assert ans["status"] not in ("failed", "opened"), ans
    assert len(T.creations(world)) == 1
    state = world.state()
    assert state["created"] == []
    assert [p["number"] for p in state["existing_prs"] if p["headRefName"] == S.BRANCH] == [44]


def test_open_pr_cli_reuses_the_matching_review_end_to_end(tmp_path):
    # covers: BO-4500c-4-ii
    # angle: reachability
    # catches: a command-line entry that does not run the base-matching choice (exit 1 / ambiguous on two reviews).
    world = _two(tmp_path, "cli", ("trunk", "release/2.0"))
    result = world.run()
    ans = S.answer_of(result)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert (ans["status"], ans["pr_number"]) == ("reused", 42), ans


def test_listed_review_for_another_branch_is_not_reused(tmp_path):
    # covers: BO-4500c-4-ii
    # angle: discrimination
    # catches: a step that trusts gh's --head filter and reuses a listed review whose head is another branch (7).
    world = F.rich_world(tmp_path, "otherhead", list_seq=[[F.listed(7, head="feature/someone-else")]])
    ans = S.run_answer(world, script=F.fast_script(tmp_path, confirmation_attempts=1))
    assert ans["status"] != "reused" and ans["pr_number"] != 7, ans
    assert len(T.gh_calls(world, "pr", "create")) == 1
