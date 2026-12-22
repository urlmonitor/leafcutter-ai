"""
MODULE: unit_tests/workflows/test_bo4500d_6_ii_fast_lane.py
GOAL: BO-4500d-6-ii - fast-lane-ship catches up through the shared step after its commit phase and before
    its pull-request phase, so a lane's pull request never opens behind main or already in conflict.
BUSINESS CONTEXT: KI-BO-20260909 occurrence c (a lane that would have deleted whole AC trees) and the shape
    of PR #1535 (a lane whose commit and main's both changed line 10). The lane runs under the
    workflow-engine harness against real repositories with the real step and reader. The push is part of
    the prose pull-request agent, so where a test needs "the branch sent to origin" it plays that agent
    after the run with a real git push of the head the lane left behind (a simulated push: this proves the
    branch handed to the pull-request phase, not the agent).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500d6_support as H  # noqa: E402
import _sync_step_support as S  # noqa: E402

ROUTE = "fast_lane"
REPLIES = ["step_fetch_failed", "deletions_found_264", "hook_failed", "unrecognised"]
REGISTER = "docs/known-issues/register.md"


def _run(tmp, world: S.World, **kw) -> H.Replay:
    return H.replay(ROUTE, world, H.install_for(tmp), tmp, **kw)


def _widget_world(tmp) -> S.World:
    w = S.World(tmp, branch="fastlane/x", files={**S.DEFAULT_FILES, "src/widget.py": S.lines("W", 20)})
    w.m1 = w.seed({"src/widget.py": S.lines("W", 9) + "B-line-10\n" + S.lines("W", 10, 11)}, "B")
    w.f1 = w.commit({"src/widget.py": S.lines("W", 9) + "LANE-line-10\n" + S.lines("W", 10, 11)}, "lane commit")
    return w


def _reply_run(tmp, name: str) -> H.Replay:
    if name == "step_fetch_failed":
        wrapper = S.Wrapper(tmp, rules=[{"sub": ["fetch"], "action": "fail"}])
        return _run(tmp, H.ab_world(tmp, ROUTE), wrapper=wrapper)
    if name == "deletions_found_264":
        w = S.World(tmp, branch="fastlane/x", files={**S.DEFAULT_FILES, REGISTER: "r1\n"})
        w.m1 = w.seed({REGISTER: S.lines("r", 265)}, "M1")
        w.f1 = w.commit({"src/own.py": "own\n"}, "lane commit")
        w.merge_in({REGISTER: "r1\n"}, "earlier lossy merge")
        w.seed({"src/d.py": "d2\n"}, "M2")
        return _run(tmp, w)
    if name == "hook_failed":
        return _run(tmp, S.sc_hook_failed(tmp))
    return H.run_kind("not_json", ROUTE, tmp)


def test_lane_runs_the_step_exactly_once_between_its_commit_and_its_pull_request_phase(tmp_path):
    # covers: BO-4500d-6-ii
    # angle: reachability
    """Exactly one dispatched command runs sync_with_main.py; its call index is after the fastlane-commit call
    and before the fastlane-pr call; one step process issued the git calls."""
    wrapper = H.pid_wrapper(tmp_path)
    rp = _run(tmp_path, H.ab_world(tmp_path, ROUTE), wrapper=wrapper)
    H.assert_step_ran(rp)
    assert len(rp.of("step")) == 1
    commit_at, pr_at = rp.call_index("fastlane-commit"), rp.call_index("fastlane-pr")
    assert commit_at is not None and pr_at is not None, [c.label for c in rp.result.agent_calls]
    assert commit_at < rp.step["call_index"] < pr_at
    recorded = [r for r in H.ancestry_log(wrapper) if S.Wrapper.subcommand(r["argv"]) in H.GIT_SUBS]
    assert recorded and len({r["ppid"] for r in recorded if "sync_with_main.py" in r["anc"][0]}) == 1


def test_branch_sent_to_origin_holds_b_and_the_new_file(tmp_path):
    # covers: BO-4500d-6-ii
    # angle: criterion
    """Playing the pull-request agent's push: B is an ancestor of origin's fastlane/x and docs/new.md is in it."""
    w = H.ab_world(tmp_path, ROUTE)
    rp = _run(tmp_path, w)
    H.assert_step_ran(rp)
    assert rp.calls_with("fastlane-pr"), "the lane never reached its pull-request phase"
    S.git(w.ws, "push", "-u", "origin", "fastlane/x")
    assert S.git(w.origin, "merge-base", "--is-ancestor", w.tip(), "refs/heads/fastlane/x", check=False).returncode == 0
    assert "new content from B" in S.git(w.origin, "show", "fastlane/x:docs/new.md").stdout


def test_pull_request_is_opened_from_the_caught_up_branch(tmp_path):
    # covers: BO-4500d-6-ii
    # angle: criterion
    """The fastlane-pr prompt names the branch and the worktree, comes after the reader, HEAD is a merge whose
    second parent is B, and the terminal payload carries the scripted pr_url."""
    w = H.ab_world(tmp_path, ROUTE)
    rp = _run(tmp_path, w)
    H.assert_step_ran(rp)
    pr = rp.calls_with("fastlane-pr")
    assert pr and pr[0].call_index > rp.reader["call_index"]
    assert "fastlane/x" in str(pr[0].prompt) and str(w.ws) in str(pr[0].prompt)
    assert len(w.parents("HEAD")) == 2 and w.parents("HEAD")[1] == w.tip()
    assert "https://github.com/example/repo/pull/1" in rp.halt_text()


def test_conflict_on_the_same_line_halts_the_lane_naming_the_file_and_the_worktree(tmp_path):
    # covers: BO-4500d-6-ii
    # angle: criterion
    """The PR #1535 shape: halt before the pull request, failing_phase names the catch-up, worktree_path is the
    workspace, and the payload lists src/widget.py in conflicted_files."""
    w = _widget_world(tmp_path)
    rp = _run(tmp_path, w)
    H.assert_step_ran(rp)
    payload = rp.result.result
    assert rp.stopped(), payload
    phase = str(payload.get("failing_phase", "")).lower()
    assert phase and ("catch" in phase or "sync" in phase), payload.get("failing_phase")
    assert payload.get("worktree_path") == str(w.ws)
    assert "src/widget.py" in (payload.get("conflicted_files") or []) or "src/widget.py" in rp.halt_text()
    assert rp.step_answer()["conflicted_files"] == ["src/widget.py"]


def test_conflict_halt_sends_nothing_to_origin_and_opens_no_pull_request(tmp_path):
    # covers: BO-4500d-6-ii
    # angle: criterion
    """Origin has no fastlane/x, its refs equal their value before the route, and fastlane-pr never ran."""
    w = _widget_world(tmp_path)
    rp = _run(tmp_path, w)
    H.assert_step_ran(rp)
    assert "refs/heads/fastlane/x" not in w.origin_refs() and w.origin_refs() == rp.before["origin"]
    assert rp.calls_with("fastlane-pr") == []


def test_conflict_halt_keeps_the_lane_commit_and_leaves_the_merge_in_progress(tmp_path):
    # covers: BO-4500d-6-ii
    # angle: criterion
    """The lane's commit is still local, the merge is in progress (MERGE_HEAD is B, src/widget.py unmerged), the
    workspace equals the one right after the step, and no release-on-commit-fail dispatch ran."""
    w = _widget_world(tmp_path)
    lane_commit = w.f1
    rp = _run(tmp_path, w)
    H.assert_step_ran(rp)
    assert lane_commit in w.commits()
    assert w.merge_head() == w.tip() and w.unmerged() == ["src/widget.py"]
    assert w.snapshot() == rp.after_step
    assert rp.calls_with("release-on-commit-fail") == []


@pytest.mark.parametrize("name", REPLIES)
def test_each_refusal_or_unrecognised_reply_stops_the_lane_with_the_readers_reason(tmp_path, name):
    # covers: BO-4500d-6-ii
    # angle: discrimination
    """Wrong versions caught: drop the decision-is-continue condition; drop the step or reader dispatch
    usable-result condition; default an unrecognised reply to continue; a gate that always allows."""
    rp = _reply_run(tmp_path, name)
    H.assert_step_ran(rp)
    assert rp.calls_with("fastlane-pr") == [] and rp.stopped(), rp.result.result
    decision, text = rp.reader_decision(), rp.halt_text()
    assert decision["decision"] != "continue" and decision["reason"], decision
    assert decision["reason"] in text, "the halt must carry the reader's reason"
    if name == "deletions_found_264":
        entry = rp.step_answer()["deleted_shared_content"][0]
        assert entry["path"] == REGISTER and entry["deleted_lines"] == 264, entry
        assert REGISTER in text and "264" in text


@pytest.mark.parametrize("name", REPLIES)
def test_stopped_catch_up_sends_nothing_and_opens_no_pull_request(tmp_path, name):
    # covers: BO-4500d-6-ii
    # angle: criterion
    """Origin's refs are unchanged and no fastlane-pr dispatch ran."""
    rp = _reply_run(tmp_path, name)
    H.assert_step_ran(rp)
    assert rp.stopped(), rp.result.result
    assert rp.world.origin_refs() == rp.before["origin"] and rp.calls_with("fastlane-pr") == []


def test_the_step_is_never_called_before_the_commit_phase_has_succeeded(tmp_path):
    # covers: BO-4500d-6-ii
    # angle: discrimination
    """Run 1: the commit reply is an error, so the step is never dispatched, the existing commit-failure halt is
    returned and the uncommitted file is untouched. Run 2: the step runs after fastlane-commit, on a clean
    workspace, once. Wrong versions caught: drop the commit-phase-succeeded condition; call the step before the
    commit phase; a gate that always allows."""
    one = tmp_path / "failed-commit"
    w1 = H.ab_world(one, ROUTE)
    w1.write({"lane_uncommitted.txt": "uncommitted lane work\n"})
    rp1 = _run(one, w1, extra={"fastlane-commit": {"status": "error", "message": "commit failed"}})
    assert rp1.of("step") == [], "the step must never be offered uncommitted work"
    assert rp1.result.result.get("failing_phase") == "commit"
    assert (Path(w1.ws) / "lane_uncommitted.txt").read_bytes() == b"uncommitted lane work\n"
    two = tmp_path / "normal"
    w2 = H.ab_world(two, ROUTE)
    rp2 = _run(two, w2)
    H.assert_step_ran(rp2)
    assert len(rp2.of("step")) == 1 and rp2.step["call_index"] > rp2.call_index("fastlane-commit")
    assert rp2.before["status"] == "", "the workspace must be clean when the step is first offered it"
