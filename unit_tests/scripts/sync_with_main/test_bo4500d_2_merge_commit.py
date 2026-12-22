"""
MODULE: unit_tests/scripts/sync_with_main/test_bo4500d_2_merge_commit.py
GOAL: BO-4500d-2 - the catch-up is always one merge commit (first parent the branch tip, second the
    fetched tip), never a rebase, squash or fast-forward, run with the workspace's checks, and it
    never rewrites a commit or pushes.
BUSINESS CONTEXT: Real repositories with a local bare origin and a recording pre-commit hook; the
    step is run as a subprocess and the repository is read back afterwards.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _sync_step_support as S  # noqa: E402


def _history(tmp_path, branch="feature/x", m2_file="m2.txt"):
    """M1 and M2 on origin main; F1 and F2 on the branch; each touches a distinct file."""
    w = S.World(tmp_path, branch=branch)
    w.m1 = w.seed({"m1.txt": "m1\n"}, "M1")
    w.m2 = w.seed({m2_file: "m2\n"}, "M2")
    if branch == "feature/x":
        w.f1 = w.commit({"f1.txt": "f1\n"}, "F1")
        w.f2 = w.commit({"f2.txt": "f2\n"}, "F2")
    return w


def test_catch_up_makes_one_two_parent_merge_commit_f2_then_m2(tmp_path):
    # covers: BO-4500d-2
    # angle: reachability
    """Wrong versions caught: swap the parents; squash into one commit; rebase onto the shared line."""
    w = _history(tmp_path)
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert w.parents() == [w.f2, w.m2]
    assert out_count(w, f"{w.f2}..HEAD", "--merges") == 1
    assert w.rev("HEAD^1") == w.f2 and w.rev("HEAD^2") == w.m2


def out_count(w, rev_range, *flags):
    return int(S.out(w.ws, "rev-list", "--count", *flags, rev_range))


def test_own_commits_keep_their_ids_and_stay_ancestors(tmp_path):
    # covers: BO-4500d-2
    # angle: discrimination
    """Wrong versions caught: rebase onto the shared line (new ids for F1 and F2)."""
    w = _history(tmp_path)
    assert w.run()["status"] == "merged"
    for own in (w.f1, w.f2):
        assert S.git(w.ws, "merge-base", "--is-ancestor", own, "HEAD", check=False).returncode == 0, own
    assert w.rev("HEAD^1~1") == w.f1


def test_merge_tree_holds_every_change_of_both_sides(tmp_path):
    # covers: BO-4500d-2
    # angle: discrimination
    """Wrong versions caught: build the merge from named paths only; drop the shared line side."""
    w = _history(tmp_path)
    assert w.run()["status"] == "merged"
    for path, content in (("m1.txt", "m1\n"), ("m2.txt", "m2\n"), ("f1.txt", "f1\n"), ("f2.txt", "f2\n")):
        assert w.show("HEAD", path) == content, path


def test_fixture_check_ran_once_for_the_merge_commit(tmp_path):
    # covers: BO-4500d-2
    # angle: discrimination
    """Wrong versions caught: commit with --no-verify; skip the installed-checks condition."""
    w = _history(tmp_path)
    assert w.hook_lines() == 0
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert w.hook_lines() == 1


def test_merge_message_names_shared_line_and_m2_id(tmp_path):
    # covers: BO-4500d-2
    # angle: criterion
    """The message names origin/main and the full id of the merged tip; a different M2 gives a different message."""
    first = _history(tmp_path / "one")
    assert first.run()["status"] == "merged"
    message_one = S.out(first.ws, "log", "-1", "--format=%B")
    assert "origin/main" in message_one and first.m2 in message_one
    second = _history(tmp_path / "two", m2_file="other.txt")
    assert second.run()["status"] == "merged"
    message_two = S.out(second.ws, "log", "-1", "--format=%B")
    assert second.m2 in message_two and message_two != message_one and first.m2 not in message_two


def test_answer_ids_are_merge_sha_m2_and_f2(tmp_path):
    # covers: BO-4500d-2
    # angle: criterion
    """merge_sha is the new HEAD, judged_against M2, head_before F2, merge_commits the one id."""
    w = _history(tmp_path)
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert answer["merge_sha"] == w.head() != w.f2
    assert answer["judged_against"] == w.m2 and answer["head_before"] == w.f2
    assert answer["merge_commits"] == [answer["merge_sha"]]


def test_origin_refs_identical_after_a_merged_call(tmp_path):
    # covers: BO-4500d-2
    # angle: real_artifact
    """Wrong version caught: push the merge commit to origin. Read from the real bare origin."""
    w = _history(tmp_path)
    before = w.origin_refs()
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert w.origin_refs() == before


def test_branch_with_no_own_commits_gets_a_merge_commit_not_a_fast_forward(tmp_path):
    # covers: BO-4500d-2
    # angle: discrimination
    """Wrong versions caught: fast-forward the branch; drop the no-fast-forward condition."""
    w = _history(tmp_path, branch="feature/y")
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert w.head() != w.m2 and w.parents() == [w.m0, w.m2]


def test_fast_forward_case_still_runs_the_check_and_answers_merged(tmp_path):
    # covers: BO-4500d-2
    # angle: criterion
    """Wrong versions caught: commit with --no-verify; fast-forward (no commit, no check)."""
    w = _history(tmp_path, branch="feature/y")
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert w.hook_lines() == 1


def test_every_outcome_keeps_every_prior_commit_with_the_same_id(tmp_path):
    # covers: BO-4500d-2
    # angle: discrimination
    """Wrong versions caught: rebase on any outcome path; reset the branch on a refusal."""
    builders = {"merged": S.sc_merged, "conflict": S.sc_conflict, "deletions_found": S.sc_lossy,
                "hook_failed": S.sc_hook_failed, "refused": S.sc_refused_main}
    for status, build in builders.items():
        w = build(tmp_path / status)
        before = w.commits()
        answer = w.run()
        assert answer["status"] == status, (status, answer.ans)
        assert set(before) <= set(w.commits()), status
        assert w.rev("HEAD") == before[0] if status != "merged" else w.rev("HEAD^1") == before[0], status


def test_no_origin_ref_changes_on_any_outcome(tmp_path):
    # covers: BO-4500d-2
    # angle: discrimination
    """Wrong versions caught: push the merge commit; push on the success path only."""
    builders = {"merged": S.sc_merged, "conflict": S.sc_conflict, "deletions_found": S.sc_lossy,
                "hook_failed": S.sc_hook_failed, "refused": S.sc_refused_main}
    for status, build in builders.items():
        w = build(tmp_path / status)
        before = w.origin_refs()
        answer = w.run()
        assert answer["status"] == status, (status, answer.ans)
        assert w.origin_refs() == before, status
