"""
MODULE: unit_tests/scripts/sync_with_main/test_bo4500d_4_continuation.py
GOAL: BO-4500d-4-iii (origin moved while the person resolved: the step finishes its own merge, then
    merges the new tip, two merge commits in one call) and -4-iv (the continuation is audited like a
    first call; changes outside the merge are refused; the step never restores, resets, stashes,
    cleans, checks out paths or aborts).
BUSINESS CONTEXT: The 2026-09-07 incident: a `git restore` mid-merge silently reverted main's side
    of a path. Real repositories; the resolver's part (edit, stage, call again) is played by the test.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _sync_step_support as S  # noqa: E402


def _moved(tmp_path, *, conflicting_m2: bool = False) -> S.World:
    """Conflict answer on M1, a staged resolution, then origin moves to M2."""
    w = S.sc_conflict(tmp_path)
    assert w.run()["status"] == "conflict"
    S.resolve_keep_both(w)
    if conflicting_m2:
        w.m2 = w.seed({"src/a.py": "L1\nL2\nM2-L3\n" + S.lines("L", 7, 4)}, "M2 changes line 3 again")
    else:
        w.m2 = w.seed({"src/d.py": "d2\n"}, "M2 (src/d.py only)")
    return w


# ---- BO-4500d-4-iii -----------------------------------------------------------------------------

def test_moved_shared_line_gets_a_second_merge_after_the_first(tmp_path):
    # covers: BO-4500d-4-iii
    # angle: reachability
    """Wrong versions caught: stop after the first merge."""
    w = _moved(tmp_path)
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    first = w.rev("HEAD^1")
    assert w.parents(first) == [w.f1, w.m1]
    assert w.parents() == [first, w.m2]


def test_answer_names_m2_and_the_last_merge_commit(tmp_path):
    # covers: BO-4500d-4-iii
    # angle: criterion
    """Wrong versions caught: report the first merge commit as merge_sha; report the old tip as judged_against."""
    w = _moved(tmp_path)
    answer = w.run()
    assert answer["judged_against"] == w.m2
    assert answer["merge_sha"] == w.head()
    assert answer["merge_commits"] == [w.rev("HEAD^1"), w.head()]


def test_second_merge_is_audited_against_m2_not_m1(tmp_path):
    # covers: BO-4500d-4-iii
    # angle: discrimination
    """Wrong versions caught: audit the finished first merge against the new tip; audit only against the old tip."""
    w = _moved(tmp_path)
    answer = w.run()
    assert answer["status"] == "merged" and answer["audit"]["compared_against"] == w.m2, answer.ans
    assert answer["deleted_shared_content"] == []


def test_first_merge_survives_a_conflict_on_the_second(tmp_path):
    # covers: BO-4500d-4-iii
    # angle: criterion
    """M2 changes line 3 of src/a.py against the resolved result: the M1 merge commit stays on the branch."""
    w = _moved(tmp_path, conflicting_m2=True)
    answer = w.run()
    assert answer["status"] == "conflict", answer.ans
    assert w.parents() == [w.f1, w.m1]


def test_second_merge_conflict_hands_off_the_new_merge(tmp_path):
    # covers: BO-4500d-4-iii
    # angle: criterion
    """conflict naming src/a.py, judged_against and MERGE_HEAD M2, no merge_sha, the M1 merge commit listed."""
    w = _moved(tmp_path, conflicting_m2=True)
    answer = w.run()
    assert answer["conflicted_files"] == ["src/a.py"] and answer["judged_against"] == w.m2, answer.ans
    assert w.merge_head() == w.m2 and answer["merge_sha"] is None
    assert answer["merge_commits"] == [w.head()]


# ---- BO-4500d-4-iv ------------------------------------------------------------------------------

def _card_continuation(tmp_path) -> S.World:
    """M1 grows card.md from 1 to 43 lines and conflicts on src/a.py; the resolution puts the card back to
    1 line (staged) and resolves src/a.py (staged)."""
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, S.CARD: "c1\n"})
    w.m1 = w.seed({"src/a.py": "L1\nL2\nM1-L3\n" + S.lines("L", 7, 4), S.CARD: S.lines("c", 43)}, "M1")
    w.f1 = w.commit({"src/a.py": "L1\nL2\nF1-L3\n" + S.lines("L", 7, 4)}, "F1")
    assert w.run()["status"] == "conflict"
    w.write({S.CARD: "c1\n", "src/a.py": "L1\nL2\nM1-L3\nF1-L3\n" + S.lines("L", 7, 4)})
    w.stage(S.CARD, "src/a.py")
    return w


def test_resolution_that_reverted_the_card_is_caught_on_the_continuation(tmp_path):
    # covers: BO-4500d-4-iv
    # angle: reachability
    """Wrong versions caught: skip the audit on a continuation; a gate that always allows."""
    answer = _card_continuation(tmp_path).run()
    assert answer["status"] == "deletions_found", answer.ans
    assert answer["deleted_shared_content"] == [{"path": S.CARD, "deleted_lines": 42, "whole_file": False}]


def test_lossy_continuation_records_nothing_and_keeps_the_merge(tmp_path):
    # covers: BO-4500d-4-iv
    # angle: discrimination
    """Wrong versions caught: abort the merge on deletions found; commit the loss."""
    w = _card_continuation(tmp_path)
    answer = w.run()
    assert answer["status"] == "deletions_found" and answer["merge_in_progress"] is True
    assert w.head() == w.f1 and w.merge_head() == w.m1 and w.hook_lines() == 0


def test_step_never_issues_restore_reset_stash_or_abort(tmp_path):
    # covers: BO-4500d-4-iv
    # angle: discrimination
    """Wrong versions caught: git restore / reset / stash mid-merge. One recording wrapper spans the conflict,
    continuation, deletions and refusal runs of this record and BO-4500d-4; the real commands still run."""
    wrapper = S.Wrapper(tmp_path)
    conflict = S.sc_conflict(tmp_path / "conflict")
    assert conflict.run(wrapper=wrapper)["status"] == "conflict"
    S.resolve_keep_both(conflict)
    assert conflict.run(wrapper=wrapper)["status"] == "merged"
    card = _card_continuation(tmp_path / "card")
    assert card.run(wrapper=wrapper)["status"] == "deletions_found"
    dirty = S.sc_conflict(tmp_path / "dirty")
    dirty.run(wrapper=wrapper)
    S.resolve_keep_both(dirty)
    dirty.write({"README.md": "edited outside the merge\n"})
    assert dirty.run(wrapper=wrapper)["status"] == "refused"
    refused = S.sc_refused_main(tmp_path / "refused")
    assert refused.run(wrapper=wrapper)["status"] == "refused"
    calls = wrapper.calls()
    assert "merge" in wrapper.subs() and "commit" in wrapper.subs(), "the real commands must have run"
    for argv in calls:
        sub = wrapper.subcommand(argv)
        assert sub not in ("restore", "reset", "stash", "clean"), argv
        assert not (sub == "merge" and "--abort" in argv), argv
        assert not (sub == "checkout" and "--" in argv), argv


def test_unrelated_unstaged_change_is_refused_naming_readme(tmp_path):
    # covers: BO-4500d-4-iv
    # angle: discrimination
    """Wrong versions caught: fold the unrelated change into the merge commit; drop the outside-the-merge condition."""
    w = S.sc_conflict(tmp_path)
    w.run()
    S.resolve_keep_both(w)
    w.write({"README.md": "edited outside the merge\n"})
    answer = w.run()
    assert answer["status"] == "refused" and answer["reason_code"] == "policy_dirty_tree", answer.ans
    assert "README.md" in answer["reason"]


def test_outside_change_refusal_leaves_file_and_merge_untouched(tmp_path):
    # covers: BO-4500d-4-iv
    # angle: failure
    """Wrong version caught: tidy the unrelated change with a restore."""
    w = S.sc_conflict(tmp_path)
    w.run()
    S.resolve_keep_both(w)
    w.write({"README.md": "edited outside the merge\n"})
    answer = w.run()
    assert answer["reason_code"] == "policy_dirty_tree" and answer["merge_in_progress"] is True
    assert (w.ws / "README.md").read_text() == "edited outside the merge\n" and w.merge_head() == w.m1


def _own_and_new(tmp_path) -> S.World:
    w = S.sc_conflict(tmp_path)
    w.commit({".allowlist": "ok.txt\n"}, "F1b adds .allowlist (origin main does not have it)")
    assert w.run()["status"] == "conflict"
    S.resolve_keep_both(w)
    w.write({".allowlist": "ok.txt\nnew.txt\n", "tools/new.sh": "#!/bin/sh\necho new\n"})
    w.stage(".allowlist", "tools/new.sh")
    return w


def test_staged_branch_own_and_new_paths_are_not_refused_as_outside_the_merge(tmp_path):
    # covers: BO-4500d-4-iv
    # angle: discrimination
    """Wrong versions caught: refuse every path the merge did not bring in; drop the staged condition."""
    answer = _own_and_new(tmp_path).run()
    assert answer["status"] != "refused" and answer["reason_code"] != "policy_dirty_tree", answer.ans


def test_staged_branch_own_and_new_paths_land_in_the_merge_commit(tmp_path):
    # covers: BO-4500d-4-iv
    # angle: real_artifact
    """Wrong versions caught: commit only the merged paths. Read the new merge commit back with git show."""
    w = _own_and_new(tmp_path)
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert len(w.parents()) == 2
    assert w.show("HEAD", ".allowlist") == "ok.txt\nnew.txt\n"
    assert w.show("HEAD", "tools/new.sh") == "#!/bin/sh\necho new\n"
