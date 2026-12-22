"""
MODULE: unit_tests/workflows/test_bo4500d_6_routes_call_catch_up.py
GOAL: BO-4500d-6 - finalize-feature (Step 2), fast-lane-ship (after commit, before the pull request) and
    quick-fix (after the changelog commit, before the push) catch up through the shared step
    (sync_with_main.py), hand its unchanged output to the answer reader, carry no catch-up logic of
    their own, and go on only when the reader says continue.
BUSINESS CONTEXT: KI-BO-20260909 - routes that pushed a branch without a fresh catch-up lost main's
    work. Proof is behavioural only (CLAUDE.md "Verify Behaviorally, Not by Grep"; ADR-086 5.2): each
    route is run under the workflow-engine harness against real repositories with a local bare
    origin, the real step and the real reader (see _bo4500d6_support.py).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500d6_support as H  # noqa: E402
import _sync_step_support as S  # noqa: E402

ROUTE = pytest.mark.parametrize("route", H.ROUTES)
GIT_RECORDED = H.GIT_SUBS


@ROUTE
def test_each_route_runs_the_step_once_and_hands_its_output_to_the_reader_unchanged(tmp_path, route):
    # covers: BO-4500d-6
    # angle: criterion
    """Exactly one dispatched command runs sync_with_main.py; the reply file holds the step's bytes; the
    second command is sync_with_main_answer.py --reply-file on that same file."""
    w = H.ab_world(tmp_path, route)
    step = H.install_for(tmp_path)
    rp = H.replay(route, w, step, tmp_path)
    H.assert_step_ran(rp)
    assert len(rp.of("step")) == 1, [r["command"] for r in rp.ran]
    target = H.reply_target(rp.step["command"])
    assert target, f"the step command does not write its output to a reply file: {rp.step['command']}"
    assert str(step) in rp.step["command"], "the step must run by absolute path from the install"
    reader_cmd = rp.reader["command"]
    assert str(step.parent / "sync_with_main_answer.py") in reader_cmd and "--reply-file" in reader_cmd
    assert target in reader_cmd, "the reader must read the very file the step wrote"
    twin = H.ab_world(tmp_path / "twin", route)
    twin_answer = twin.run(script=step)
    sent = rp.step_answer()
    assert sent["status"] == twin_answer["status"] == "merged"
    assert set(sent) == set(twin_answer.ans), "the reply file must hold the step's own answer, unaltered"
    assert rp.step["reply_text"].strip().startswith("{") and rp.step["reply_text"].count("\n") <= 1


@ROUTE
def test_branch_carries_one_merge_commit_whose_second_parent_is_b_and_whose_tree_holds_new_rule(tmp_path, route):
    # covers: BO-4500d-6
    # angle: criterion
    """After the catch-up point the branch holds one merge commit (second parent B) holding B's new file."""
    w = H.ab_world(tmp_path, route)
    before = set(w.commits())
    rp = H.replay(route, w, H.install_for(tmp_path), tmp_path)
    H.assert_step_ran(rp)
    parents = w.parents("HEAD")
    assert len(parents) == 2 and parents[1] == w.tip(), parents
    assert "new content from B" in w.show("HEAD", H.NEW_FILE[route])
    added = set(w.commits()) - before
    assert len(added) == 2 and w.head() in added and w.tip() in added, "one merge commit beyond B itself"


@ROUTE
def test_route_goes_on_only_after_the_reader_answers_continue(tmp_path, route):
    # covers: BO-4500d-6
    # angle: discrimination
    """Normal run: the next step is dispatched after the reader's dispatch. A reader dispatch with no usable
    result, or a stop decision, never lets the route go on. Wrong versions caught: revert the fix; drop the
    decision-is-continue condition; drop the step or reader dispatch usable-result condition; a gate that
    always allows."""
    w = H.ab_world(tmp_path / "ok", route)
    rp = H.replay(route, w, H.install_for(tmp_path / "ok"), tmp_path / "ok")
    H.assert_step_ran(rp)
    nxt = rp.next_step_calls()
    reader_at = rp.call_index(rp.reader["label"])
    assert nxt, f"{route}: the route never reached its next step after a continue"
    assert min(c.call_index for c in nxt) > reader_at, "the next step must come after the reader's dispatch"
    bad_readers = {
        "declined": {"declined": True, "agent": "shell-runner", "reason": "cannot run"},
        "prose": "Done, it all looks fine, carry on.",
        "continue_without_exit_status": {"decision": "continue", "reason": None, "reason_code": None, "payload": {}},
    }
    for name, reply in bad_readers.items():
        sub = tmp_path / name
        w2 = H.ab_world(sub, route)
        rp2 = H.replay(route, w2, H.install_for(sub), sub, overrides={"reader": reply})
        assert rp2.step is not None and rp2.reader is not None, f"{route}/{name}: catch-up was not dispatched"
        assert rp2.next_step_calls() == [], f"{route}/{name}: went on after an unusable reader reply"
    sub = tmp_path / "stop"
    w3 = H.ab_world(sub, route)
    step3 = H.install_for(sub)
    H.stand_in_step(step3, "merge done\n")
    rp3 = H.replay(route, w3, step3, sub)
    assert rp3.reader is not None and rp3.next_step_calls() == [], "a stop decision must not let the route go on"


@ROUTE
def test_every_git_call_at_the_catch_up_point_comes_from_the_steps_own_process(tmp_path, route):
    # covers: BO-4500d-6
    # angle: criterion
    """Every recorded fetch, merge, merge-base and commit call has the step (sync_with_main.py) in its process
    ancestry, and one step process issued them."""
    wrapper = H.pid_wrapper(tmp_path)
    w = H.ab_world(tmp_path, route)
    rp = H.replay(route, w, H.install_for(tmp_path), tmp_path, wrapper=wrapper)
    H.assert_step_ran(rp)
    recorded = [r for r in H.ancestry_log(wrapper) if S.Wrapper.subcommand(r["argv"]) in GIT_RECORDED]
    assert recorded, "the recorder saw no fetch, merge or commit: the step did not run its git calls through PATH"
    for r in recorded:
        assert any("sync_with_main.py" in a for a in r["anc"]), (r["argv"], r["anc"])
    step_parents = {r["ppid"] for r in recorded if "sync_with_main.py" in r["anc"][0] and "python" in r["anc"][0]}
    assert len(step_parents) == 1, step_parents


@ROUTE
def test_the_route_issues_no_git_command_of_its_own_at_the_catch_up_point(tmp_path, route):
    # covers: BO-4500d-6
    # angle: criterion
    """From the first catch-up dispatch to the reader's, exactly two shell-runner calls, with the two published
    command lines; no prompt in the window names a git command; no git call came from outside the step."""
    wrapper = H.pid_wrapper(tmp_path)
    w = H.ab_world(tmp_path, route)
    step = H.install_for(tmp_path)
    rp = H.replay(route, w, step, tmp_path, wrapper=wrapper)
    H.assert_step_ran(rp)
    lo, hi = rp.step["call_index"], rp.reader["call_index"]
    window = [c for c in rp.result.agent_calls if lo <= c.call_index <= hi]
    assert len(window) == 2, [c.label for c in window]
    assert all(c.agent_type == "shell-runner" for c in window)
    assert re.fullmatch(r'python3 "?' + re.escape(str(step)) + r'"? --workspace .+ > .+ 2>> .+', rp.step["command"]), rp.step["command"]
    assert re.fullmatch(r'python3 "?' + re.escape(str(step.parent / "sync_with_main_answer.py")) + r'"? --reply-file .+',
                        rp.reader["command"]), rp.reader["command"]
    for c in window:
        assert not re.search(r"\bgit\s+(-C\s+\S+\s+)?(fetch|merge|merge-base|commit|reset|restore|checkout|stash|clean|status)\b",
                             str(c.prompt)), c.prompt
    outside = [r for r in H.ancestry_log(wrapper) if S.Wrapper.subcommand(r["argv"]) in GIT_RECORDED
               and not any("sync_with_main.py" in a for a in r["anc"])]
    assert outside == [], outside


@ROUTE
@pytest.mark.parametrize("kind", H.REPLY_KINDS)
def test_each_listed_reply_stops_the_route_before_its_next_step(tmp_path, route, kind):
    # covers: BO-4500d-6
    # angle: discrimination
    """Nine replies, three routes. Wrong versions caught: revert the fix; drop the decision-is-continue
    condition; drop the step or reader dispatch usable-result condition; default an unrecognised reply to
    continue; a gate that always allows."""
    rp = H.run_kind(kind, route, tmp_path)
    assert rp.step is not None, f"{route}/{kind}: the route never dispatched the catch-up step"
    if kind == "prose_step_decline":
        assert rp.reader is None, "the reader must not be dispatched after a step dispatch with no usable result"
    else:
        assert rp.reader is not None, f"{route}/{kind}: the reader was never dispatched"
    assert rp.next_step_calls() == [], f"{route}/{kind}: went on to {[c.label for c in rp.next_step_calls()]}"
    assert rp.stopped(), f"{route}/{kind}: not a halt: {rp.result.result}"


@ROUTE
@pytest.mark.parametrize("kind", ["conflict_unmerged_paths", "deletions_found", "dirty_tree"])
def test_halt_carries_the_readers_reason_conflicted_files_and_deleted_line_counts(tmp_path, route, kind):
    # covers: BO-4500d-6
    # angle: criterion
    """The halt holds the reader's reason, every conflicted file, and every deleted path with its count, all
    taken from the real step answer rather than retyped."""
    rp = H.run_kind(kind, route, tmp_path)
    H.assert_step_ran(rp)
    assert rp.stopped(), rp.result.result
    text, answer, decision = rp.halt_text(), rp.step_answer(), rp.reader_decision()
    assert decision["decision"] != "continue", decision
    if decision["reason"]:
        assert decision["reason"] in text, "the halt must carry the reader's reason"
    if kind == "conflict_unmerged_paths":
        assert answer["conflicted_files"] == ["docs/x.md", "src/a.py"]
        for f in answer["conflicted_files"]:
            assert f in text, f
    elif kind == "deletions_found":
        assert answer["deleted_shared_content"], answer
        for entry in answer["deleted_shared_content"]:
            assert entry["path"] in text and str(entry["deleted_lines"]) in text, entry
    else:
        assert answer["reason_code"] == "policy_dirty_tree" and answer["reason_code"] in text


@ROUTE
@pytest.mark.parametrize("kind", ["dirty_tree", "deletions_found", "conflict_unmerged_paths", "hook_failed", "empty"])
def test_origin_refs_are_unchanged_and_no_pull_request_is_opened_after_a_halt(tmp_path, route, kind):
    # covers: BO-4500d-6
    # angle: criterion
    """Origin's refs are the same before and after; no dispatch opens or merges a pull request."""
    rp = H.run_kind(kind, route, tmp_path)
    H.assert_step_ran(rp)
    assert rp.stopped(), rp.result.result
    assert rp.world.origin_refs() == rp.before["origin"]
    pr_labels = {"fastlane-pr", "push-and-pr", "step-4-merge-pr", "step-4-merge-gate"}
    assert not pr_labels & {c.label for c in rp.result.agent_calls}
    assert not [c for c in rp.result.agent_calls if (c.phase_name or "").startswith("Step 4")]


@ROUTE
@pytest.mark.parametrize("kind", ["conflict_unmerged_paths", "hook_failed"])
def test_no_hand_off_decision_lets_a_route_go_on(tmp_path, route, kind):
    # covers: BO-4500d-6
    # angle: discrimination
    """A real conflict (reader: hand_off_resolver) and a real hook failure (reader: hand_off_check) never let
    the route go on and never dispatch a conflict-resolver. Wrong versions caught: revert the fix; treat either
    hand-off as continue; drop the decision-is-continue condition; a gate that always allows."""
    rp = H.run_kind(kind, route, tmp_path)
    H.assert_step_ran(rp)
    expected = {"conflict_unmerged_paths": "hand_off_resolver", "hook_failed": "hand_off_check"}[kind]
    assert rp.reader_decision()["decision"] == expected
    assert rp.next_step_calls() == []
    assert rp.stopped(), rp.result.result
    assert [c for c in rp.result.agent_calls if c.agent_type == "conflict-resolver"] == []


@ROUTE
@pytest.mark.parametrize("kind", ["conflict_unmerged_paths", "deletions_found", "hook_failed"])
def test_a_merge_in_progress_is_left_exactly_as_the_step_left_it(tmp_path, route, kind):
    # covers: BO-4500d-6
    # angle: criterion
    """The workspace after the route equals the workspace right after the step (head, merge head, index,
    status, files digest, stash, origin); a merge the step left in progress is still in progress."""
    rp = H.run_kind(kind, route, tmp_path)
    H.assert_step_ran(rp)
    assert rp.after_step is not None and rp.world.snapshot() == rp.after_step
    if rp.step_answer().get("merge_in_progress"):
        assert rp.world.merge_head() is not None


@ROUTE
@pytest.mark.parametrize("kind", ["conflict_unmerged_paths", "deletions_found", "hook_failed"])
def test_the_route_does_not_abort_restore_reset_checkout_stash_or_dispatch_the_resolver(tmp_path, route, kind):
    # covers: BO-4500d-6
    # angle: criterion
    """No recorded git call from outside the step is an abort, restore, reset, checkout, stash or clean;
    git's unmerged list is untouched; no conflict-resolver; after the halt finalize dispatches only its
    baseline-worktree cleanup."""
    wrapper = H.pid_wrapper(tmp_path)
    rp = H.run_kind(kind, route, tmp_path, wrapper=wrapper)
    H.assert_step_ran(rp)
    forbidden = {"restore", "reset", "checkout", "stash", "clean"}
    for r in H.ancestry_log(wrapper):
        if any("sync_with_main.py" in a for a in r["anc"]):
            continue
        sub = S.Wrapper.subcommand(r["argv"])
        assert sub not in forbidden and not (sub == "merge" and "--abort" in r["argv"]), r["argv"]
    answer = rp.step_answer()
    if answer.get("conflicted_files"):
        assert rp.world.unmerged() == answer["conflicted_files"]
    assert [c for c in rp.result.agent_calls if c.agent_type == "conflict-resolver"] == []
    if route == "finalize":
        after = {c.label for c in rp.result.agent_calls if c.call_index > rp.reader["call_index"]}
        assert after <= {"cleanup-baseline-worktree"}, after


@ROUTE
def test_reply_file_and_log_land_inside_the_git_directory_and_never_dirty_the_tree(tmp_path, route):
    # covers: BO-4500d-6
    # angle: real_artifact
    """Read the artifacts back from disk: the reply file named in the step command sits under the git
    directory and held the step's one JSON answer, its stderr went to the log named in the same command, and
    neither shows in git status. A second run in the same workspace never reads the first run's reply."""
    w = H.ab_world(tmp_path, route)
    step = H.install_for(tmp_path)
    rp = H.replay(route, w, step, tmp_path)
    H.assert_step_ran(rp)
    command = rp.step["command"]
    reply = H.reply_target(command)
    log = re.search(r'2>>\s*"((?:[^"\\]|\\.)*)"', command)
    assert reply and log, command
    git_dirs = {Path(S.out(w.ws, "rev-parse", "--absolute-git-dir")).resolve(),
                Path(S.out(w.ws, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()}
    for artifact in (Path(reply).resolve(), Path(log.group(1)).resolve()):
        assert any(g in artifact.parents for g in git_dirs), f"{artifact} is not under the git directory {git_dirs}"
    assert Path(log.group(1)).is_file(), "the step's stderr log was never written"
    assert json.loads(rp.step["reply_text"])["status"] == "merged"
    assert S.out(w.ws, "status", "--porcelain") == ""
    again = H.replay(route, w, step, tmp_path / "again", overrides={"step": H.PROSE_DECLINE})
    assert again.step is not None and again.reader is None, "a stale reply must never be read after a declined step"
