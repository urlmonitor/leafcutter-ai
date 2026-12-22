"""
MODULE: unit_tests/scripts/sync_with_main/test_bo4500d_5_regressions.py
GOAL: BO-4500d-5 - the regression of every known incident the catch-up step replaces runs against
    the step itself: R1 (2026-07-23 clean merge carrying an earlier loss), R2 (2026-09-07 restore
    mid-merge), R3 (stale ref plus a committed bad merge), R4 (the four KI-BO-20260909 shapes),
    R5 (narrowed fetch rule), R6 (a check that could not look), R7 (FIN-100h unrecognised reply).
BUSINESS CONTEXT: Behavioural only: real repositories with a local bare origin, the step and the
    answer reader run as subprocesses with argument lists. No test reads a workflow or step file and
    none spawns the package build.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _sync_step_support as S  # noqa: E402

FORBIDDEN_SOURCES = ("finalize-" + "feature", "quick-" + "fix.js", "build" + ".py", "workflows/" + "finalize")
REGISTER = "docs/known-issues/register.md"


def _card_continuation(tmp_path) -> S.World:
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, S.CARD: "c1\n"})
    w.m1 = w.seed({"src/a.py": "L1\nL2\nM1-L3\n" + S.lines("L", 7, 4), S.CARD: S.lines("c", 43)}, "M1")
    w.f1 = w.commit({"src/a.py": "L1\nL2\nF1-L3\n" + S.lines("L", 7, 4)}, "F1")
    assert w.run()["status"] == "conflict"
    w.write({S.CARD: "c1\n", "src/a.py": "L1\nL2\nM1-L3\nF1-L3\n" + S.lines("L", 7, 4)})
    w.stage(S.CARD, "src/a.py")
    return w


def _r3(tmp_path) -> S.World:
    """A committed lossy merge of M1, origin still M1, the local ref left at M0 under a narrowed fetch rule."""
    w = S.sc_lossy(tmp_path, advance=False)
    w.sh("config", "remote.origin.fetch", "+refs/heads/never-mapped:refs/remotes/origin/never-mapped")
    w.sh("update-ref", "refs/remotes/origin/main", w.m0)
    return w


def _could_not_look(tmp_path) -> dict[str, S.Run]:
    parent = tmp_path / "parent"
    inside = S.World(parent / "feature-x")
    return {
        "outside_working_tree": inside.run("--workspace", str(parent), workspace=False),
        "missing_shared_line": S.run_in(S.empty_origin_workspace(tmp_path / "empty")),
        "unreadable_comparison": S.sc_merged(tmp_path / "u").run(wrapper=S.Wrapper(tmp_path, S.AUDIT_FAIL)),
        "zero_count_different_trees": S.sc_merged(tmp_path / "z").run(wrapper=S.Wrapper(tmp_path, S.AUDIT_BLANK)),
    }


def _ki_shapes(tmp_path) -> dict[str, tuple[S.World, dict[str, str]]]:
    """Four synthetic repositories shaped like the four KI-BO-20260909 occurrences: (world, what main gained)."""
    shapes = {}
    gained = {"scripts/run_hook.py": "print('hook')\n", "unit_tests/test_run_hook.py": "def test_hook():\n    pass\n",
              "docs/known-issues/ki-record.md": S.lines("record line ", 233)}
    w = S.World(tmp_path / "script")
    w.seed(gained, "M1 adds a script, its test and its 233-line record")
    w.commit({"src/own.py": "own\n"}, "F1")
    shapes["script_test_record"] = (w, gained)

    gained = {"docs/acceptance-criteria/a/AC-1.yaml": S.lines("ac1 ", 12), "docs/acceptance-criteria/a/AC-2.yaml": S.lines("ac2 ", 9),
              "docs/acceptance-criteria/b/AC-3.yaml": S.lines("ac3 ", 7), "docs/adr/ADR-77.md": S.lines("adr ", 40)}
    w = S.World(tmp_path / "trees")
    w.seed(gained, "M1 adds two whole AC trees and an ADR")
    w.commit({"src/own.py": "own\n"}, "F1")
    shapes["ac_trees_and_adr"] = (w, gained)

    base = S.lines("reg ", 20)
    w = S.World(tmp_path / "register", files={**S.DEFAULT_FILES, REGISTER: base})
    appended = S.lines("appended ", 264)
    w.seed({REGISTER: base + appended, "docs/acceptance-criteria/c/AC-4.yaml": S.lines("ac4 ", 5),
            "docs/acceptance-criteria/d/AC-5.yaml": S.lines("ac5 ", 5)}, "M1 adds two AC trees and appends 264 register lines")
    w.commit({REGISTER: "own line at the top\n" + base}, "F1 edits the register elsewhere")
    shapes["register_appended"] = (w, {REGISTER: appended, "docs/acceptance-criteria/c/AC-4.yaml": S.lines("ac4 ", 5),
                                       "docs/acceptance-criteria/d/AC-5.yaml": S.lines("ac5 ", 5)})

    w = S.World(tmp_path / "minutes", files={**S.DEFAULT_FILES, "scripts/commit_guardian/run_hook.py": "old\n",
                                              "unit_tests/commit_guardian/test_run_hook.py": "old test\n"})
    gained = {"scripts/commit_guardian/run_hook.py": "old\nnew behaviour\n",
              "unit_tests/commit_guardian/test_run_hook.py": "old test\nnew test\n"}
    w.seed(gained, "M1 (minutes old) changes run_hook.py and its tests")
    w.commit({"src/own.py": "own\n"}, "F1")
    shapes["minutes_old_merge"] = (w, {"scripts/commit_guardian/run_hook.py": "new behaviour\n",
                                       "unit_tests/commit_guardian/test_run_hook.py": "new test\n"})
    return shapes


def _survives(w: S.World, gained: dict[str, str], tip: str) -> None:
    for path, content in gained.items():
        present = w.show("HEAD", path)
        for line in content.splitlines():
            assert line in present.splitlines(), (path, line)
    deleted = 0
    for row in S.out(w.ws, "diff", "--numstat", tip, "HEAD").splitlines():
        added, removed, _path = row.split("\t", 2)
        assert removed != "-", row
        deleted += int(removed)
    assert deleted == 0, f"{deleted} lines of the shared line's content are missing from the branch"


def test_each_incident_regression_runs_the_step_as_a_command_in_a_real_repository(tmp_path):
    # covers: BO-4500d-5
    # angle: reachability
    """Builds R1, R2, R3 and R6 in real repositories and runs the step as a subprocess in each; this module
    never opens a workflow, agent or step file and never spawns the package build."""
    source = Path(__file__).read_text(encoding="utf-8")
    for token in FORBIDDEN_SOURCES:
        assert token not in source, token  # the tokens above are split, so the list does not match itself
    assert S.sc_lossy(tmp_path / "r1").run()["status"] == "deletions_found"
    assert _card_continuation(tmp_path / "r2").run()["status"] == "deletions_found"
    assert _r3(tmp_path / "r3").run()["status"] == "deletions_found"
    for name, run in _could_not_look(tmp_path / "r6").items():
        assert run["status"] == "refused", (name, run.ans)


def test_r1_clean_merge_carrying_an_earlier_loss_is_stopped(tmp_path):
    # covers: BO-4500d-5
    # angle: discrimination
    """R1 (2026-07-23). Wrong versions caught: remove the audit; run it three-dot; skip it after a clean merge."""
    w = S.sc_lossy(tmp_path)
    before = w.head()
    answer = w.run()
    assert answer["status"] == "deletions_found", answer.ans
    assert w.head() == before and len(w.parents()) == 2 and int(S.out(w.ws, "rev-list", "--count", f"{before}..HEAD")) == 0


def test_r2_restore_mid_merge_is_caught_and_never_issued_by_the_step(tmp_path):
    # covers: BO-4500d-5
    # angle: discrimination
    """R2 (2026-09-07). Wrong versions caught: skip the audit on a continuation; issue git restore or reset
    mid-merge. A resolution that put the card back to 1 line is stopped on the continuation."""
    w = _card_continuation(tmp_path)
    wrapper = S.Wrapper(tmp_path)
    answer = w.run(wrapper=wrapper)
    assert answer["status"] == "deletions_found", answer.ans
    assert answer["deleted_shared_content"][0]["deleted_lines"] == 42
    assert "merge" in wrapper.subs() or "commit" in wrapper.subs() or "diff" in wrapper.subs(), "the real git must have run"
    assert not {"restore", "reset", "stash", "clean"} & set(wrapper.subs()), wrapper.subs()


def test_r3_stale_ref_and_committed_bad_merge_are_caught(tmp_path):
    # covers: BO-4500d-5
    # angle: discrimination
    """R3 (2026-09-07). Wrong versions caught: read a ref the call did not just update; answer up_to_date on
    ancestry alone (the stale M0 is contained, the fetched M1 is judged)."""
    w = _r3(tmp_path)
    assert w.rev("refs/remotes/origin/main") == w.m0 != w.m1
    answer = w.run()
    assert answer["judged_against"] == w.m1, answer.ans
    assert answer["status"] == "deletions_found" and answer["status"] != "up_to_date"


def test_r4_four_ki_20260909_shapes_keep_every_line_of_main(tmp_path):
    # covers: BO-4500d-5
    # angle: discrimination
    """R4 (KI-BO-20260909). Wrong versions caught: answer merged without merging the fetched tip; compare
    only files present in both trees."""
    for name, (w, gained) in _ki_shapes(tmp_path).items():
        tip = w.tip()
        answer = w.run()
        assert answer["status"] == "merged", (name, answer.ans)
        _survives(w, gained, tip)


def test_r5_narrowed_fetch_rule_does_not_leave_the_comparison_ref_stale(tmp_path):
    # covers: BO-4500d-5
    # angle: discrimination
    """R5 (KI-BO-20260909 finding). Wrong version caught: fetch origin main then compare against origin/main."""
    w = S.sc_narrowed(tmp_path)
    assert w.rev("refs/remotes/origin/main") == w.m0
    assert w.run()["status"] == "merged"
    assert w.rev("refs/remotes/origin/main") == w.m1


def test_r6_a_check_that_could_not_look_is_never_reported_clean(tmp_path):
    # covers: BO-4500d-5
    # angle: discrimination
    """R6 (KI-CG-20260901 style). Wrong versions caught: report a could-not-look case as clean; read a
    comparison failure as no differences."""
    for name, run in _could_not_look(tmp_path).items():
        assert run["status"] == "refused" and run["status"] not in ("up_to_date", "merged"), (name, run.ans)


def test_r7_reader_never_defaults_an_unrecognised_reply_to_continue(tmp_path):
    # covers: BO-4500d-5
    # angle: discrimination
    """R7 (FIN-100h). Wrong version caught: default an unrecognised reply to continue."""
    real_refused = S.sc_refused_main(tmp_path).run()
    replies = [real_refused.out, "", "not json at all\n", '{"status": "already_up_to_date"}\n', '{"status": "merged"}\n']
    for reply in replies:
        assert S.decision(reply)["decision"] == "stop", reply


def test_four_ki_20260909_histories_each_answer_merged(tmp_path):
    # covers: BO-4500d-5
    # angle: criterion
    """Four synthetic repositories shaped like the four occurrences are each caught up: merged."""
    shapes = _ki_shapes(tmp_path)
    assert len(shapes) == 4
    for name, (w, _gained) in shapes.items():
        answer = w.run()
        assert answer["status"] == "merged", (name, answer.ans)


def test_every_gained_file_and_line_of_main_survives_on_the_branch(tmp_path):
    # covers: BO-4500d-5
    # angle: real_artifact
    """Read each branch tree back: every file and line main gained since the cut is present and the numstat
    of the fetched tip against the branch shows zero deleted lines. Wrong versions caught: answer merged
    without merging the fetched tip; compare only files present in both trees."""
    for name, (w, gained) in _ki_shapes(tmp_path).items():
        tip = w.tip()
        assert w.run()["status"] == "merged", name
        _survives(w, gained, tip)


def test_finalize_behaviours_that_still_hold_are_reproved_against_the_step_and_reader(tmp_path):
    # covers: BO-4500d-5
    # angle: criterion
    """FIN-100b-1: a clean merge answers merged (run the step). FIN-100h: a refused answer and an
    unrecognised reply, piped into the reader CLI, never map to continue. Nothing here reads a JS body."""
    assert S.sc_merged(tmp_path / "clean").run()["status"] == "merged"
    refused = S.sc_refused_main(tmp_path / "refused").run()
    assert S.decision(refused.out)["decision"] != "continue"
    assert S.decision("garbled reply that is not an answer")["decision"] != "continue"
