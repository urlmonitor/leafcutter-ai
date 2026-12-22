"""
MODULE: unit_tests/scripts/sync_with_main/test_bo4500d_4_conflict.py
GOAL: BO-4500d-4 (a conflict ends in one answer naming every conflicted file and leaves the merge in
    progress for the resolver; a second call continues it), -4-i (a staged file still holding
    conflict markers is reported, never committed) and -4-ii (a merge, rebase or cherry-pick the step
    did not start is refused and left exactly as found).
BUSINESS CONTEXT: The conflict-resolver node works from git's live conflict list, so abort-then-resolve
    hands it nothing. Real repositories; the step runs as a subprocess; the resolver's part is played
    by the test (edit, stage, call again).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _sync_step_support as S  # noqa: E402

UNCHANGED = ("head", "merge_head", "index", "status", "files", "stash")


# ---- BO-4500d-4 ---------------------------------------------------------------------------------

def test_conflict_answer_lists_both_files_sorted(tmp_path):
    # covers: BO-4500d-4
    # angle: reachability
    """src/new.py (added by M1) merges cleanly and is not listed."""
    answer = S.sc_conflict(tmp_path).run()
    assert answer["status"] == "conflict", answer.ans
    assert answer["conflicted_files"] == ["docs/x.md", "src/a.py"]


def test_conflict_answer_uses_the_resolvers_key_names(tmp_path):
    # covers: BO-4500d-4
    # angle: criterion
    """base_branch and head_branch, not branch or base."""
    answer = S.sc_conflict(tmp_path).run()
    assert answer["base_branch"] == "origin/main" and answer["head_branch"] == "feature/x", answer.ans
    assert "branch" not in answer.ans and "base" not in answer.ans


def test_conflict_records_no_merge_commit(tmp_path):
    # covers: BO-4500d-4
    # angle: criterion
    """HEAD is still F1."""
    w = S.sc_conflict(tmp_path)
    assert w.run()["status"] == "conflict"
    assert w.head() == w.f1 and w.hook_lines() == 0


def test_merge_is_left_in_progress_with_gits_own_unmerged_list(tmp_path):
    # covers: BO-4500d-4
    # angle: discrimination
    """Wrong versions caught: abort the merge before handing off."""
    w = S.sc_conflict(tmp_path)
    answer = w.run()
    assert w.unmerged() == answer["conflicted_files"]
    assert w.merge_head() == answer["judged_against"] == w.m1
    assert "src/new.py" in S.out(w.ws, "diff", "--cached", "--name-only").splitlines()
    assert (w.ws / "src" / "new.py").is_file()


def test_merge_in_progress_flag_is_true_on_conflict_and_false_elsewhere(tmp_path):
    # covers: BO-4500d-4
    # angle: criterion
    """true on the conflict answer; false on merged and on a refusal."""
    assert S.sc_conflict(tmp_path / "c").run()["merge_in_progress"] is True
    assert S.sc_merged(tmp_path / "m").run()["merge_in_progress"] is False
    refused = S.sc_refused_main(tmp_path / "r").run()
    assert refused["status"] == "refused" and refused["merge_in_progress"] is False


def test_second_call_treats_its_own_merge_as_a_continuation(tmp_path):
    # covers: BO-4500d-4
    # angle: discrimination
    """Wrong versions caught: refuse staged resolutions as a dirty tree; treat any merge in progress as foreign."""
    w = S.sc_conflict(tmp_path)
    assert w.run()["status"] == "conflict"
    S.resolve_keep_both(w)
    answer = w.run()
    assert answer["reason_code"] not in ("policy_dirty_tree", "policy_foreign_operation_in_progress"), answer.ans
    assert answer["status"] == "merged", answer.ans


def test_continuation_fetches_again_before_judging(tmp_path):
    # covers: BO-4500d-4
    # angle: discrimination
    """Wrong version caught: reuse the first call's tip without fetching."""
    w = S.sc_conflict(tmp_path)
    wrapper = S.Wrapper(tmp_path)
    assert w.run(wrapper=wrapper)["status"] == "conflict"
    first = wrapper.subs().count("fetch")
    assert first >= 1
    S.resolve_keep_both(w)
    assert w.run(wrapper=wrapper)["status"] == "merged"
    assert wrapper.subs().count("fetch") > first


def test_continuation_audits_exactly_like_a_first_call(tmp_path):
    # covers: BO-4500d-4
    # angle: discrimination
    """Wrong versions caught: skip the audit on a continuation. A resolution that drops M1's docs/x.md
    line is stopped as on a first call."""
    ok = S.sc_conflict(tmp_path / "ok")
    ok.run()
    S.resolve_keep_both(ok)
    merged = ok.run()
    assert merged["status"] == "merged" and merged["audit"]["compared_against"] == ok.m1, merged.ans
    bad = S.sc_conflict(tmp_path / "bad")
    bad.run()
    bad.write({"src/a.py": "L1\nL2\nM1-L3\nF1-L3\n" + S.lines("L", 7, 4), "docs/x.md": "F1-x1\nx2\n"})
    bad.stage("src/a.py", "docs/x.md")
    stopped = bad.run()
    assert stopped["status"] == "deletions_found", stopped.ans
    assert [item["path"] for item in stopped["deleted_shared_content"]] == ["docs/x.md"]


def test_continuation_commit_runs_checks_with_parents_f1_then_m1(tmp_path):
    # covers: BO-4500d-4
    # angle: discrimination
    """Wrong versions caught: commit with --no-verify; swap the parent order."""
    w = S.sc_conflict(tmp_path)
    w.run()
    S.resolve_keep_both(w)
    assert w.run()["status"] == "merged"
    assert w.hook_lines() == 1
    assert w.parents() == [w.f1, w.m1]


def test_continuation_merge_sha_is_the_recorded_commit(tmp_path):
    # covers: BO-4500d-4
    # angle: criterion
    """Wrong version caught: read merge_sha before the commit is recorded."""
    w = S.sc_conflict(tmp_path)
    w.run()
    S.resolve_keep_both(w)
    answer = w.run()
    assert answer["status"] == "merged" and answer["merge_sha"] == w.head() != w.f1, answer.ans


def test_conflict_call_never_edits_a_conflicted_file_or_aborts(tmp_path):
    # covers: BO-4500d-4
    # angle: discrimination
    """Wrong versions caught: abort before handing off; resolve the files itself. The bytes equal what a
    plain `git merge` writes in a reference clone."""
    w = S.sc_conflict(tmp_path)
    answer = w.run()
    reference = tmp_path / "reference"
    S.git(tmp_path, "clone", str(w.origin), str(reference))
    S.git(reference, "fetch", str(w.ws), "feature/x")
    S.git(reference, "checkout", "-b", "feature/x", "FETCH_HEAD")
    S.git(reference, "merge", "--no-commit", "--no-ff", "origin/main", check=False)
    assert answer["conflicted_files"]
    for path in answer["conflicted_files"]:
        assert (w.ws / path).read_bytes() == (reference / path).read_bytes(), path
    assert w.merge_head() is not None


# ---- BO-4500d-4-i -------------------------------------------------------------------------------

def test_staged_file_with_markers_is_reported_as_still_conflicted(tmp_path):
    # covers: BO-4500d-4-i
    # angle: reachability
    """Wrong versions caught: check only git's unmerged list; drop the marker scan."""
    w, _first = S.sc_markers(tmp_path)
    answer = w.run()
    assert answer["status"] == "conflict", answer.ans
    assert answer["conflicted_files"] == ["src/a.py"] and answer["reason_code"] == "conflict_markers_remain"


def test_marker_answer_carries_reason_code_conflict_markers_remain(tmp_path):
    # covers: BO-4500d-4-i
    # angle: discrimination
    """Wrong versions caught: conflict_unmerged_paths for a staged file holding markers; drop the scan.
    Both kinds at once is still conflict_markers_remain; an unmerged file alone is conflict_unmerged_paths."""
    w, _first = S.sc_markers(tmp_path / "markers")
    assert w.run()["reason_code"] == "conflict_markers_remain"
    both = S.sc_conflict(tmp_path / "both")
    both.run()
    both.write({"docs/x.md": "<<<<<<< HEAD\nF1-x1\n=======\nM1-x1\n>>>>>>> origin/main\nx2\n"})
    both.stage("docs/x.md")
    assert "src/a.py" in both.unmerged()
    assert both.run()["reason_code"] == "conflict_markers_remain"
    only = S.sc_conflict(tmp_path / "only").run()
    assert only["reason_code"] == "conflict_unmerged_paths", only.ans


def test_answer_reader_decides_stop_for_the_real_markers_answer(tmp_path):
    # covers: BO-4500d-4-i
    # angle: discrimination
    """Wrong versions caught: map conflict to a resolver hand-off by status alone. The step's real stdout
    goes through the published answer reader CLI."""
    w, _first = S.sc_markers(tmp_path)
    answer = w.run()
    result = S.decision(answer.out)
    assert result["decision"] == "stop" and result["decision"] != "hand_off_resolver", result
    assert result["reason"] == answer["reason"]
    assert result["payload"] == {"conflicted_files": ["src/a.py"]}


def test_marker_refusal_records_nothing_and_keeps_the_merge(tmp_path):
    # covers: BO-4500d-4-i
    # angle: discrimination
    """Wrong version caught: commit a file that still holds markers."""
    w, _first = S.sc_markers(tmp_path)
    w.run()
    assert w.head() == w.f1 and w.merge_head() == w.m1 and w.hook_lines() == 0


def test_partly_resolved_merge_reports_the_unmerged_file_only(tmp_path):
    # covers: BO-4500d-4-i
    # angle: criterion
    """docs/x.md resolved and staged, src/a.py left unmerged."""
    w = S.sc_conflict(tmp_path)
    w.run()
    w.write({"docs/x.md": "M1-x1\nF1-x1\nx2\n"})
    w.stage("docs/x.md")
    answer = w.run()
    assert answer["status"] == "conflict" and answer["conflicted_files"] == ["src/a.py"], answer.ans
    assert answer["reason_code"] == "conflict_unmerged_paths" and w.head() == w.f1


def test_setext_heading_underline_is_not_a_conflict_marker(tmp_path):
    # covers: BO-4500d-4-i
    # angle: discrimination
    """Wrong version caught: treat a lone equals line as a marker."""
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, "docs/guide.md": "Guide\n=====\nbody\n"})
    w.m1 = w.seed({"docs/guide.md": "Guide\n=====\nm1 body\n"}, "M1")
    w.f1 = w.commit({"docs/guide.md": "Guide\n=====\nf1 body\n"}, "F1")
    assert w.run()["conflicted_files"] == ["docs/guide.md"]
    w.write({"docs/guide.md": "Guide\n=====\nm1 body\nf1 body\n"})
    w.stage("docs/guide.md")
    answer = w.run()
    assert answer["status"] == "merged" and answer["reason_code"] is None, answer.ans


# ---- BO-4500d-4-ii ------------------------------------------------------------------------------

def _topic(w: S.World, name="topic/y") -> str:
    """A branch off M0 with its own change to line 3 of src/a.py; back on the workspace branch afterwards."""
    w.sh("checkout", "-b", name, w.m0)
    topic = w.commit({"src/a.py": "L1\nL2\nT-L3\n" + S.lines("L", 7, 4)}, "topic change")
    w.sh("checkout", w.branch)
    return topic


def _behind_with_own_a(tmp_path) -> S.World:
    w = S.World(tmp_path)
    w.m1 = w.seed({"src/b.py": "b1\n"}, "M1")
    w.f1 = w.commit({"src/a.py": "L1\nL2\nF1-L3\n" + S.lines("L", 7, 4)}, "F1")
    return w


def _git_names(w: S.World) -> set[str]:
    base = w.ws / ".git"
    skip = {"objects", "logs", "refs"}
    return {str(p.relative_to(base)) for p in base.rglob("*") if p.is_file() and p.relative_to(base).parts[0] not in skip}


def test_hand_made_merge_in_progress_is_refused_naming_its_commit(tmp_path):
    # covers: BO-4500d-4-ii
    # angle: reachability
    """Wrong versions caught: treat any merge in progress as the step's continuation; a gate that always allows."""
    w = _behind_with_own_a(tmp_path)
    topic = _topic(w)
    assert w.sh("merge", "topic/y", check=False).returncode != 0 and w.merge_head() == topic
    answer = w.run()
    assert answer["status"] == "refused" and answer["reason_code"] == "policy_foreign_operation_in_progress", answer.ans
    assert topic in answer["reason"] and "merge" in answer["reason"].lower()
    assert answer["merge_in_progress"] is False


def test_foreign_merge_state_is_left_exactly_as_it_was(tmp_path):
    # covers: BO-4500d-4-ii
    # angle: failure
    """Wrong version caught: abort the foreign merge."""
    w = _behind_with_own_a(tmp_path)
    _topic(w)
    w.sh("merge", "topic/y", check=False)
    before = w.snapshot()
    assert w.run()["reason_code"] == "policy_foreign_operation_in_progress"
    after = w.snapshot()
    for key in UNCHANGED:
        assert after[key] == before[key], key


def test_stale_record_from_an_aborted_merge_is_not_a_continuation(tmp_path):
    # covers: BO-4500d-4-ii
    # angle: discrimination
    """Wrong versions caught: match the continuation record without comparing the merged commit; treat any
    merge in progress as the step's continuation. The stale record is not deleted."""
    w = S.sc_conflict(tmp_path)
    # Built before the first call: git refuses a checkout while that call's merge is in progress.
    topic = _topic(w)
    assert w.run()["status"] == "conflict"
    w.sh("merge", "--abort")
    assert w.sh("merge", "topic/y", check=False).returncode != 0 and w.merge_head() == topic
    names = _git_names(w)
    answer = w.run()
    assert answer["reason_code"] == "policy_foreign_operation_in_progress", answer.ans
    assert topic in answer["reason"]
    assert names <= _git_names(w), names - _git_names(w)


def test_rebase_in_progress_is_refused_and_untouched(tmp_path):
    # covers: BO-4500d-4-ii
    # angle: discrimination
    """Wrong version caught: check for a merge only. A real rebase stopped on a conflict."""
    w = _behind_with_own_a(tmp_path)
    w.seed({"src/a.py": "L1\nL2\nM1-L3\n" + S.lines("L", 7, 4)}, "M2 conflicts with F1")
    w.fetch()
    assert w.sh("rebase", "origin/main", check=False).returncode != 0
    state = w.ws / ".git" / "rebase-merge"
    assert state.is_dir()
    before = S.tree_digest(state, skip=())
    answer = w.run()
    assert answer["status"] == "refused" and "rebase" in answer["reason"].lower(), answer.ans
    assert state.is_dir() and S.tree_digest(state, skip=()) == before


def test_cherry_pick_in_progress_is_refused_and_untouched(tmp_path):
    # covers: BO-4500d-4-ii
    # angle: discrimination
    """Wrong version caught: check for a merge and a rebase only. A real cherry-pick stopped on a conflict."""
    w = _behind_with_own_a(tmp_path)
    topic = _topic(w)
    assert w.sh("cherry-pick", topic, check=False).returncode != 0
    head_file = w.ws / ".git" / "CHERRY_PICK_HEAD"
    assert head_file.is_file()
    before = head_file.read_text()
    answer = w.run()
    reason = answer["reason"].lower()
    assert answer["status"] == "refused" and ("cherry-pick" in reason or "cherry pick" in reason), answer.ans
    assert head_file.is_file() and head_file.read_text() == before
