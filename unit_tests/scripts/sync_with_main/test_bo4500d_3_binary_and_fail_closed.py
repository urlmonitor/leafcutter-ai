"""
MODULE: unit_tests/scripts/sync_with_main/test_bo4500d_3_binary_and_fail_closed.py
GOAL: BO-4500d-3-iv (binary files are never read as zero) and -3-viii (four fail-closed attribution
    shapes: a repeated brace, a deleted file that main then extended, a renamed file that main then
    extended, a binary both sides replaced).
BUSINESS CONTEXT: When the step cannot prove a removal was the branch's own, it is shared loss.
    Every history is real commits in a real repository with an earlier merge commit of M1 on the
    branch; origin then moves to M2 (src/d.py only) and the step runs as a subprocess.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _sync_step_support as S  # noqa: E402

LOGO = "assets/logo.png"
P0, P1, P2 = b"\x89PNG-P0\x00\x00\x01", b"\x89PNG-P1\x00\x00\x02", b"\x89PNG-P2\x00\x00\x03"
BINARY = {"path": LOGO, "deleted_lines": "binary", "whole_file": False}


def entry(path, lines, whole=False):
    return {"path": path, "deleted_lines": lines, "whole_file": whole}


# ---- BO-4500d-3-iv ------------------------------------------------------------------------------

def _lost_binary(tmp_path) -> S.World:
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, LOGO: P0})
    w.seed({LOGO: P2}, "M1 replaces the logo")
    w.commit({"src/own.py": "own\n"}, "F1")
    w.merge_in({LOGO: P0}, "earlier merge of M1 keeping the old binary")
    w.seed({"src/d.py": "d2\n"}, "M2")
    return w


def _own_binary(tmp_path) -> S.World:
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, LOGO: P0})
    w.seed({"src/b.py": "b1\n"}, "M1 (not the logo)")
    w.commit({LOGO: P1}, "F1 replaces the logo")
    return w


def test_lost_binary_change_answers_deletions_found(tmp_path):
    # covers: BO-4500d-3-iv
    # angle: reachability
    """Wrong versions caught: parse a numstat dash as zero (the loss is then invisible)."""
    run = _lost_binary(tmp_path).run()
    assert run.proc.returncode == 1 and "Traceback" not in run.err, run.err[-400:]
    assert run["status"] == "deletions_found", run.ans


def test_binary_loss_is_listed_as_binary_never_zero(tmp_path):
    # covers: BO-4500d-3-iv
    # angle: discrimination
    """Wrong versions caught: parse numstat dash as zero. The count is the string binary, not 0."""
    answer = _lost_binary(tmp_path).run()
    assert answer["deleted_shared_content"] == [BINARY], answer.ans
    assert answer["deleted_shared_content"][0]["deleted_lines"] != 0


def test_branch_own_binary_change_does_not_halt(tmp_path):
    # covers: BO-4500d-3-iv
    # angle: discrimination
    """Wrong version caught: every deletion halts."""
    answer = _own_binary(tmp_path).run()
    assert answer["status"] == "merged", answer.ans


def test_own_binary_change_is_listed_as_binary_and_shared_loss_is_empty(tmp_path):
    # covers: BO-4500d-3-iv
    # angle: criterion
    """own_deletions names the logo as binary; deleted_shared_content is an empty list."""
    answer = _own_binary(tmp_path).run()
    assert answer["own_deletions"] == [BINARY], answer.ans
    assert answer["deleted_shared_content"] == []


# ---- BO-4500d-3-viii ----------------------------------------------------------------------------

B0 = "a() {\n  x\n}\nb() {\n  y\n}\n// t1\n// t2\n// t3\n"
B1 = B0 + "}\n"
BF1 = "a() {\n  x\n}\n  y\n// t1\n// t2\n// t3\n"


def _finish(w: S.World, override: dict | None) -> S.World:
    w.merge_in(override, "earlier merge of M1")
    w.seed({"src/d.py": "d2\n"}, "M2")
    return w


def scenario_brace(tmp_path) -> S.World:
    """F1 removed `b() {` and one closing brace; M1 appended a closing brace the earlier merge lost."""
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, "src/b.js": B0})
    w.seed({"src/b.js": B1}, "M1 appends a closing brace")
    w.commit({"src/b.js": BF1}, "F1 removes b() { and a brace")
    return _finish(w, {"src/b.js": BF1})


def scenario_deleted_then_extended(tmp_path) -> S.World:
    """F1 deleted tools/old.sh (30 lines); M1 extended it by 5; the earlier merge kept it deleted."""
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, "tools/old.sh": S.lines("o", 30)})
    w.seed({"tools/old.sh": S.lines("o", 30) + S.lines("n", 5)}, "M1 extends old.sh")
    w.commit({"tools/old.sh": None}, "F1 deletes old.sh")
    return _finish(w, {"tools/old.sh": None})


def scenario_renamed_then_extended(tmp_path) -> S.World:
    """F1 renamed docs/a.md (20 lines) to docs/b.md; M1 appended 4 lines to docs/a.md."""
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, "docs/a.md": S.lines("a", 20)})
    w.seed({"docs/a.md": S.lines("a", 20) + S.lines("n", 4)}, "M1 extends a.md")
    w.sh("mv", "docs/a.md", "docs/b.md")
    w.sh("commit", "--no-verify", "-m", "F1 renames a.md to b.md")
    return _finish(w, None)


def scenario_binary_both(tmp_path) -> S.World:
    """F1 replaced the logo P0 with P1, M1 replaced it with P2; the earlier merge kept P1."""
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, LOGO: P0})
    w.seed({LOGO: P2}, "M1 replaces the logo with P2")
    w.commit({LOGO: P1}, "F1 replaces the logo with P1")
    return _finish(w, {LOGO: P1})


FOUR = {"brace": scenario_brace, "old_sh": scenario_deleted_then_extended, "rename": scenario_renamed_then_extended,
        "binary": scenario_binary_both}


def test_all_four_fail_closed_fixtures_answer_deletions_found(tmp_path):
    # covers: BO-4500d-3-viii
    # angle: reachability
    """Wrong versions caught: match own deletions by text; attribute a missing file to the branch because
    an ordinary commit deleted or renamed it; call a binary the branch ever changed its own."""
    for name, build in FOUR.items():
        answer = build(tmp_path / name).run()
        assert answer["status"] == "deletions_found" and answer["status"] != "merged", (name, answer.ans)


def test_repeated_brace_appended_by_main_is_one_shared_loss_line(tmp_path):
    # covers: BO-4500d-3-viii
    # angle: discrimination
    """Wrong versions caught: match own deletions by line text ignoring the occurrence; subtract counts."""
    answer = scenario_brace(tmp_path).run()
    assert answer["deleted_shared_content"] == [entry("src/b.js", 1)], answer.ans


def test_branch_own_two_lines_of_src_b_js_are_still_listed(tmp_path):
    # covers: BO-4500d-3-viii
    # angle: discrimination
    """`b() {` and the brace F1 removed are the branch's own two lines."""
    answer = scenario_brace(tmp_path).run()
    assert answer["own_deletions"] == [entry("src/b.js", 2)], answer.ans


def test_lines_main_added_to_a_deleted_file_are_shared_loss(tmp_path):
    # covers: BO-4500d-3-viii
    # angle: discrimination
    """Wrong version caught: attribute a whole missing file to the branch because an ordinary commit deleted it."""
    answer = scenario_deleted_then_extended(tmp_path).run()
    assert answer["deleted_shared_content"] == [entry("tools/old.sh", 5, True)], answer.ans


def test_branch_share_of_the_deleted_file_is_its_thirty_lines(tmp_path):
    # covers: BO-4500d-3-viii
    # angle: discrimination
    """Wrong versions caught: give the branch the 35 lines of the shared tree; attribute the whole file to the branch."""
    answer = scenario_deleted_then_extended(tmp_path).run()
    assert answer["own_deletions"] == [entry("tools/old.sh", 30, True)], answer.ans


def test_lines_main_added_to_a_renamed_path_are_shared_loss(tmp_path):
    # covers: BO-4500d-3-viii
    # angle: discrimination
    """Same whether or not git reports the change as a rename."""
    answer = scenario_renamed_then_extended(tmp_path).run()
    assert answer["deleted_shared_content"] == [entry("docs/a.md", 4, True)], answer.ans


def test_lines_the_old_path_had_at_the_rename_are_the_branch_own(tmp_path):
    # covers: BO-4500d-3-viii
    # angle: discrimination
    """Wrong versions caught: attribute the whole missing file to the branch; drop the own-ordinary-commit condition."""
    answer = scenario_renamed_then_extended(tmp_path).run()
    assert answer["own_deletions"] == [entry("docs/a.md", 20, True)], answer.ans


def test_newer_binary_from_main_is_shared_loss_reported_as_binary(tmp_path):
    # covers: BO-4500d-3-viii
    # angle: discrimination
    """Wrong version caught: a binary the branch ever changed is the branch's own (a string, never 0)."""
    answer = scenario_binary_both(tmp_path).run()
    assert answer["deleted_shared_content"] == [BINARY], answer.ans


def test_binary_replaced_by_f1_from_p0_is_not_an_own_deletion(tmp_path):
    # covers: BO-4500d-3-viii
    # angle: discrimination
    """F1 replaced P0 and the fetched tip has P2, so the logo is not the branch's own deletion."""
    answer = scenario_binary_both(tmp_path).run()
    assert answer["status"] == "deletions_found", answer.ans
    assert all(item["path"] != LOGO for item in answer["own_deletions"]), answer["own_deletions"]
