"""
MODULE: unit_tests/scripts/sync_with_main/test_bo4500d_3_audit.py
GOAL: BO-4500d-3, -3-iii, -3-v, -3-vi, -3-vii - the additive-only audit: a two-dot comparison of the
    result with the tip fetched in this call halts on a loss of the shared line's content (also
    when an earlier merge made it, also when the branch is already up to date) and lists, without
    halting, what the branch's own ordinary commits deleted, attributed line by line.
BUSINESS CONTEXT: The 2026-07-23 and 2026-09-07 incidents. Every history is built as real commits
    in real repositories; the step runs as a subprocess; answers and repository are read back.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _sync_step_support as S  # noqa: E402

A = S.DEFAULT_FILES["src/a.py"]
CARD2 = "docs/cards/c.md"


def entry(path, lines, whole=False):
    return {"path": path, "deleted_lines": lines, "whole_file": whole}


def _own_deletion(tmp_path) -> S.World:
    """M0 a 10-line src/a.py and a 1-line card; M1 appends 2 lines and grows the card to 43; F1 deletes
    line 5 of src/a.py and adds a file."""
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, CARD2: "c1\n"})
    w.m1 = w.seed({"src/a.py": A + "A1\nA2\n", CARD2: S.lines("c", 43)}, "M1")
    w.f1 = w.commit({"src/a.py": A.replace("L5\n", ""), "src/new_b.py": "nb\n"}, "F1 deletes L5")
    return w


def _split(tmp_path, *, also_drop_l7=False) -> S.World:
    """L1..L10 at the base; F1 removes L5; M1 appends N1..N3; an earlier merge of M1 lost N1..N3 (and L7);
    origin then moves to M2 changing only src/d.py."""
    w = S.World(tmp_path)
    w.seed({"src/a.py": A + "N1\nN2\nN3\n"}, "M1")
    w.commit({"src/a.py": A.replace("L5\n", "")}, "F1 removes L5")
    result = A.replace("L5\n", "")
    if also_drop_l7:
        result = result.replace("L7\n", "")
    w.merge_in({"src/a.py": result}, "earlier merge of M1 losing the appended lines")
    w.seed({"src/d.py": "d2\n"}, "M2")
    return w


# ---- BO-4500d-3 ---------------------------------------------------------------------------------

def test_own_ordinary_deletion_does_not_stop_the_catch_up(tmp_path):
    # covers: BO-4500d-3
    # angle: reachability
    """Wrong versions caught: every deletion halts; drop the own-ordinary-commit condition."""
    answer = _own_deletion(tmp_path).run()
    assert answer["status"] == "merged", answer.ans


def test_audit_compares_against_the_tip_fetched_in_this_call(tmp_path):
    # covers: BO-4500d-3
    # angle: discrimination
    """Wrong versions caught: compare against the pre-fetch ref; compare against the merge base."""
    w = _own_deletion(tmp_path)
    assert w.rev("refs/remotes/origin/main") == w.m0 != w.m1
    answer = w.run()
    assert answer["audit"]["compared_against"] == answer["judged_against"] == w.m1


def test_own_removal_is_not_reported_as_shared_content_loss(tmp_path):
    # covers: BO-4500d-3
    # angle: criterion
    """F1's deletion is not main's content."""
    answer = _own_deletion(tmp_path).run()
    assert answer["status"] == "merged" and answer["deleted_shared_content"] == []


def test_own_deletion_is_listed_with_its_line_count(tmp_path):
    # covers: BO-4500d-3
    # angle: criterion
    """own_deletions names src/a.py with one line, not a whole file."""
    answer = _own_deletion(tmp_path).run()
    assert answer["own_deletions"] == [entry("src/a.py", 1)], answer.ans


def test_clean_merge_carrying_an_earlier_loss_answers_deletions_found(tmp_path):
    # covers: BO-4500d-3
    # angle: discrimination
    """Wrong versions caught: three-dot against the merge base; skip the audit after a clean merge."""
    w = S.sc_lossy(tmp_path)
    answer = w.run()
    assert answer["status"] == "deletions_found" and answer["reason_code"] == "deletions_of_shared_content", answer.ans


def test_lost_card_lines_are_counted_against_the_fresh_tip(tmp_path):
    # covers: BO-4500d-3
    # angle: discrimination
    """Wrong versions caught: three-dot against the merge base; audit only lines present in the merge base."""
    answer = S.sc_lossy(tmp_path, card=CARD2).run()
    assert answer["deleted_shared_content"] == [entry(CARD2, 42)], answer.ans


def test_deletions_found_is_answered_before_any_merge_commit(tmp_path):
    # covers: BO-4500d-3
    # angle: discrimination
    """Wrong version caught: audit after the merge commit is recorded."""
    w = S.sc_lossy(tmp_path)
    before = w.head()
    assert w.run()["status"] == "deletions_found"
    assert w.head() == before and w.hook_lines() == 0


def test_deletions_found_leaves_the_merge_in_progress(tmp_path):
    # covers: BO-4500d-3
    # angle: criterion
    """Wrong version caught: abort the merge on deletions found. A second call after the lines are
    restored finishes it."""
    w = S.sc_lossy(tmp_path)
    lossy_head = w.head()
    answer = w.run()
    assert answer["merge_in_progress"] is True and w.merge_head() == w.m2
    w.write({S.CARD: S.lines("c", 43)})
    w.stage(S.CARD)
    second = w.run()
    assert second["status"] == "merged", second.ans
    assert w.parents() == [lossy_head, w.m2]


def test_one_file_split_between_own_and_shared_loss_is_attributed_per_line(tmp_path):
    # covers: BO-4500d-3
    # angle: discrimination
    """Wrong versions caught: attribute removals per file as yes/no; subtract the branch's own count."""
    answer = _split(tmp_path).run()
    assert answer["status"] == "deletions_found", answer.ans
    assert answer["deleted_shared_content"] == [entry("src/a.py", 3)]


def test_own_deletion_is_the_line_f1_removed_not_just_a_count_of_one(tmp_path):
    # covers: BO-4500d-3
    # angle: discrimination
    """Wrong versions caught: list own deletions by count; match by text ignoring the occurrence. In the
    variant an earlier merge also dropped L7 (which F1 did not remove): own stays 1, shared becomes 4."""
    answer = _split(tmp_path / "base").run()
    assert answer["own_deletions"] == [entry("src/a.py", 1)], answer.ans
    variant = _split(tmp_path / "variant", also_drop_l7=True).run()
    assert variant["own_deletions"] == [entry("src/a.py", 1)], variant.ans
    assert variant["deleted_shared_content"] == [entry("src/a.py", 4)], variant.ans


# ---- BO-4500d-3-iii -----------------------------------------------------------------------------

def test_committed_lossy_merge_is_not_blessed_as_up_to_date(tmp_path):
    # covers: BO-4500d-3-iii
    # angle: reachability
    """Wrong versions caught: answer up_to_date on ancestry alone; a gate that always allows."""
    answer = S.sc_lossy(tmp_path, advance=False).run()
    assert answer["status"] == "deletions_found" and answer["status"] != "up_to_date", answer.ans


def test_up_to_date_path_counts_forty_two_deleted_lines(tmp_path):
    # covers: BO-4500d-3-iii
    # angle: discrimination
    """Wrong version caught: skip the audit when the shared line is an ancestor."""
    answer = S.sc_lossy(tmp_path, advance=False).run()
    assert answer["deleted_shared_content"] == [entry(S.CARD, 42)], answer.ans


def test_up_to_date_path_makes_no_commit_and_starts_no_merge(tmp_path):
    # covers: BO-4500d-3-iii
    # angle: discrimination
    """Wrong version caught: start a no-op merge on an up-to-date branch."""
    w = S.sc_lossy(tmp_path, advance=False)
    before = w.head()
    answer = w.run()
    assert answer["judged_against"] == w.m1
    assert w.head() == before and w.merge_head() is None
    assert answer["merge_in_progress"] is False and answer["merge_sha"] is None and answer["merge_commits"] == []


def _f3(tmp_path) -> S.World:
    """M1's src/a.py has L1..L12; the branch merged M1 keeping all 12; ordinary commit F3 deleted L7."""
    w = S.World(tmp_path)
    w.m1 = w.seed({"src/a.py": A + "L11\nL12\n"}, "M1")
    w.commit({"src/own.py": "own\n"}, "F1")
    w.merge_in()
    w.commit({"src/a.py": (A + "L11\nL12\n").replace("L7\n", "")}, "F3 deletes L7")
    return w


def test_clean_up_to_date_answer_still_carries_audit_figures(tmp_path):
    # covers: BO-4500d-3-iii
    # angle: criterion
    """audit.compared_against is M1, both tree ids are present, files_differing is above zero."""
    w = _f3(tmp_path)
    answer = w.run()
    assert answer["status"] == "up_to_date", answer.ans
    audit = answer["audit"]
    assert audit["compared_against"] == answer["judged_against"] == w.m1
    assert S.is_sha(audit["result_tree"]) and S.is_sha(audit["shared_tree"]) and audit["files_differing"] > 0


def test_own_removals_are_listed_and_head_unchanged_on_the_up_to_date_path(tmp_path):
    # covers: BO-4500d-3-iii
    # angle: discrimination
    """Wrong versions caught: drop the own-ordinary-commit condition; every deletion halts."""
    w = _f3(tmp_path)
    before = w.head()
    answer = w.run()
    assert answer["own_deletions"] == [entry("src/a.py", 1)], answer.ans
    assert answer["deleted_shared_content"] == []
    assert w.head() == before and w.merge_head() is None


# ---- BO-4500d-3-v -------------------------------------------------------------------------------

KEEP = "keep1\nkeep2\nkeep3\n"
LEGACY = "def legacy_export():\n    a = 1\n    b = 2\n    c = 3\n    return a\n"


def _export_world(tmp_path, *, removed_in) -> S.World:
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, "src/export.py": KEEP})
    w.seed({"src/export.py": KEEP + LEGACY}, "M1 adds legacy_export")
    if removed_in == "ordinary_commit":
        w.merge_in()
        w.commit({"src/export.py": KEEP}, "F3 removes legacy_export")
    else:
        w.merge_in({"src/export.py": KEEP}, "merge of M1 resolved by removing legacy_export")
    w.seed({"src/d.py": "d2\n"}, "M2")
    return w


def test_deliberate_removal_in_an_ordinary_commit_does_not_halt(tmp_path):
    # covers: BO-4500d-3-v
    # angle: reachability
    """Wrong version caught: every deletion halts."""
    answer = _export_world(tmp_path, removed_in="ordinary_commit").run()
    assert answer["status"] == "merged", answer.ans


def test_deliberate_removal_stays_visible_in_own_deletions(tmp_path):
    # covers: BO-4500d-3-v
    # angle: criterion
    """own_deletions lists src/export.py with the 5 removed lines."""
    answer = _export_world(tmp_path, removed_in="ordinary_commit").run()
    assert answer["own_deletions"] == [entry("src/export.py", 5)], answer.ans


def test_ordinary_commit_removal_is_not_shared_content_loss(tmp_path):
    # covers: BO-4500d-3-v
    # angle: discrimination
    """Wrong versions caught: every deletion halts; drop the own-ordinary-commit condition."""
    answer = _export_world(tmp_path, removed_in="ordinary_commit").run()
    assert answer["status"] == "merged" and answer["deleted_shared_content"] == []


def test_same_removal_inside_a_merge_resolution_halts(tmp_path):
    # covers: BO-4500d-3-v
    # angle: discrimination
    """Same final tree, but the removal was made inside the merge commit of M1: shared loss. Wrong versions
    caught: count any deletion reachable from the branch tip as own; a gate that always allows."""
    ordinary = _export_world(tmp_path / "a", removed_in="ordinary_commit")
    in_merge = _export_world(tmp_path / "b", removed_in="merge_resolution")
    assert S.out(ordinary.ws, "rev-parse", "HEAD^{tree}") == S.out(in_merge.ws, "rev-parse", "HEAD^{tree}")
    answer = in_merge.run()
    assert answer["status"] == "deletions_found", answer.ans
    assert answer["deleted_shared_content"] == [entry("src/export.py", 5)]


# ---- BO-4500d-3-vi ------------------------------------------------------------------------------

ADR = "docs/adr/ADR-041.md"


def _adr_world(tmp_path) -> S.World:
    w = S.World(tmp_path)
    w.seed({ADR: S.lines("adr", 120)}, "M1 adds the ADR")
    w.commit({"src/own.py": "own\n"}, "F1")
    w.merge_in({ADR: None}, "earlier merge of M1 missing the ADR")
    w.seed({"src/d.py": "d2\n"}, "M2")
    return w


def test_whole_file_missing_from_an_earlier_merge_answers_deletions_found(tmp_path):
    # covers: BO-4500d-3-vi
    # angle: reachability
    """Wrong versions caught: compare only files present in both trees."""
    answer = _adr_world(tmp_path).run()
    assert answer["status"] == "deletions_found", answer.ans


def test_missing_file_is_listed_whole_with_its_line_count(tmp_path):
    # covers: BO-4500d-3-vi
    # angle: discrimination
    """Wrong versions caught: compare only files in both trees; count a missing file as zero."""
    answer = _adr_world(tmp_path).run()
    assert answer["deleted_shared_content"] == [entry(ADR, 120, True)], answer.ans


def test_branch_own_file_deletion_is_listed_whole_and_merges(tmp_path):
    # covers: BO-4500d-3-vi
    # angle: criterion
    """Wrong version caught: every deletion halts."""
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, "tools/old.sh": S.lines("o", 30)})
    w.seed({"src/b.py": "b1\n"}, "M1 (does not touch tools/old.sh)")
    w.commit({"tools/old.sh": None}, "F1 deletes tools/old.sh")
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert answer["own_deletions"] == [entry("tools/old.sh", 30, True)]


# ---- BO-4500d-3-vii -----------------------------------------------------------------------------

def _count_subtraction(tmp_path) -> S.World:
    """M0 docs/x.md A..E; F1 deletes B; M1 deletes B and appends F; the earlier merge of M1 leaves A,C,D,E."""
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, "docs/x.md": "A\nB\nC\nD\nE\n"})
    w.seed({"docs/x.md": "A\nC\nD\nE\nF\n"}, "M1 deletes B and appends F")
    w.commit({"docs/x.md": "A\nC\nD\nE\n"}, "F1 deletes B")
    w.merge_in({"docs/x.md": "A\nC\nD\nE\n"}, "earlier merge of M1 without F")
    w.m2 = w.seed({"src/d.py": "d2\n"}, "M2")
    return w


def test_count_subtraction_fixture_answers_deletions_found(tmp_path):
    # covers: BO-4500d-3-vii
    # angle: reachability
    """Wrong versions caught: subtract the branch's own deletion count; match by count per file; a gate that always allows."""
    answer = _count_subtraction(tmp_path).run()
    assert answer["status"] == "deletions_found" and answer["status"] != "merged", answer.ans


def test_lost_line_f_is_listed_as_one_shared_line_of_docs_x(tmp_path):
    # covers: BO-4500d-3-vii
    # angle: discrimination
    """Wrong versions caught: subtract the own count; match per file by count. The lost line is F."""
    answer = _count_subtraction(tmp_path).run()
    assert answer["deleted_shared_content"] == [entry("docs/x.md", 1)], answer.ans


def test_own_deletions_is_empty_because_b_is_not_in_the_fetched_tip(tmp_path):
    # covers: BO-4500d-3-vii
    # angle: discrimination
    """Wrong version caught: list every line the branch deleted regardless of the fetched tip."""
    answer = _count_subtraction(tmp_path).run()
    assert answer["own_deletions"] == [], answer.ans


def test_count_subtraction_fixture_leaves_the_merge_in_progress_with_no_commit(tmp_path):
    # covers: BO-4500d-3-vii
    # angle: discrimination
    """Wrong versions caught: abort the merge on deletions found; record the merge commit before the audit."""
    w = _count_subtraction(tmp_path)
    before = w.head()
    answer = w.run()
    assert w.head() == before and w.merge_head() == w.m2
    assert answer["merge_in_progress"] is True


def _duplicate_text(tmp_path) -> S.World:
    """Review M-2: F1 removes the line 'common'; main later adds a different 'common' line elsewhere in
    f.txt; the earlier merge resolution drops only main's new 'common'; origin then moves to M2 (src/d.py)."""
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, "f.txt": "head\ncommon\ntail\n"})
    w.seed({"f.txt": "head\ntail\ncommon\n"}, "M1 drops the base common and adds another one")
    w.commit({"f.txt": "head\ntail\n"}, "F1 removes common")
    w.merge_in({"f.txt": "head\ntail\n"}, "earlier merge dropping main's common")
    w.seed({"src/d.py": "d2\n"}, "M2")
    return w


def test_duplicate_line_text_is_not_matched_to_the_branchs_own_removal(tmp_path):
    # covers: BO-4500d-3
    # angle: discrimination
    """Wrong version caught: match own deletions by line text, ignoring which occurrence."""
    answer = _duplicate_text(tmp_path).run()
    assert answer["status"] == "deletions_found", answer.ans
    assert answer["deleted_shared_content"] == [entry("f.txt", 1)], answer.ans
    assert answer["own_deletions"] == [], answer.ans


def _ambiguous_repeat(tmp_path) -> S.World:
    """D1 ambiguity: F1 removes the line 'dup' of f.txt; main keeps it and adds a second 'dup' at the end;
    the earlier merge result holds one 'dup' (at the base place), so main's added occurrence is the one
    lost, but the tip has more 'dup' lines than were lost and text alone cannot say which went."""
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, "f.txt": "head\ndup\ntail\n"})
    w.seed({"f.txt": "head\ndup\ntail\ndup\n"}, "M1 adds a second dup")
    w.commit({"f.txt": "head\ntail\n"}, "F1 removes dup")
    w.merge_in({"f.txt": "head\ndup\ntail\n"}, "earlier merge losing main's added dup")
    w.seed({"src/d.py": "d2\n"}, "M2")
    return w


def test_ambiguous_repeated_line_loss_counts_as_shared(tmp_path):
    # covers: BO-4500d-3
    # angle: discrimination
    """Wrong version caught: credit a lost line to the branch when its text occurs more often in the tip
    than was lost (equal origin of one occurrence is not proof that this one went)."""
    answer = _ambiguous_repeat(tmp_path).run()
    assert answer["status"] == "deletions_found", answer.ans
    assert answer["deleted_shared_content"] == [entry("f.txt", 1)], answer.ans
    assert answer["own_deletions"] == [], answer.ans
