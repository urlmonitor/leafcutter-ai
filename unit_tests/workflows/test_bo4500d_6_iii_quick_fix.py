"""
MODULE: unit_tests/workflows/test_bo4500d_6_iii_quick_fix.py
GOAL: BO-4500d-6-iii - quick-fix catches up through the shared step after its changelog commit and before
    its push, and a refusal (a dirty tree or missing commit checks included) stops the push instead of
    sending stale work.
BUSINESS CONTEXT: KI-BO-20260909 names quick-fix Phase 7.1 as a path that pushed stale work (occurrence a,
    233 lines lost on a fix branch). quick-fix runs under the workflow-engine harness against real
    repositories with the real step and reader. The push is step 1 of the prose push-and-pr agent, so
    where a test needs "the branch sent to origin" it plays that agent after the run with a real git push
    of the head quick-fix left behind (a simulated push: this proves the head handed to the push step).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500d6_support as H  # noqa: E402
import _sync_step_support as S  # noqa: E402
from _workflow_engine_workspace import shell_step_reply  # noqa: E402

ROUTE = "quick_fix"
LISTED = ["conflict_unmerged_paths", "deletions_found", "hook_failed", "empty", "already_up_to_date"]
CONTINUE = {"decision": "continue", "reason": None, "reason_code": None,
            "payload": {"judged_against": "0" * 40, "merge_sha": None, "check_sources_changed": False}}
PUSH_NOT_OPENED = {"status": "ok", "branch": "fix/x", "pr_opened": False, "pr_url": "",
                   "compare_url": "https://github.com/org/repo/compare/main...fix/x",
                   "pr_command": 'gh pr create --base main --head "fix/x" --title "t" --body-file /tmp/b.md'}
PUSH_OPENED = {"status": "ok", "branch": "fix/x", "pr_opened": True, "pr_url": "https://github.com/org/repo/pull/77"}
SCRIPTED_CONTINUE = {"step": shell_step_reply("", 0), "reader": shell_step_reply(json.dumps(CONTINUE), 0)}


def _run(tmp, world: S.World, **kw) -> H.Replay:
    return H.replay(ROUTE, world, H.install_for(tmp), tmp, **kw)


def _dirty_world(tmp) -> tuple[S.World, str]:
    w = S.World(tmp, branch="fix/x", files={**S.DEFAULT_FILES, "notes/todo.md": "todo\n"})
    w.m1 = w.seed({"scripts/new_check.py": "new check\n"}, "B")
    fix = w.commit({"src/own.py": "own\n"}, "fix commit")
    w.write({"notes/todo.md": "todo, edited before quick-fix started\n"})
    return w, fix


def _no_checks_world(tmp) -> S.World:
    w = S.World(tmp, branch="fix/x", hook=None)
    w.m1 = w.seed({"scripts/new_check.py": "new check\n"}, "B")
    w.commit({"src/own.py": "own\n"}, "fix commit")
    return w


def _listed_run(tmp, name: str) -> H.Replay:
    if name == "conflict_unmerged_paths":
        w = S.World(tmp, branch="fix/x", files={**S.DEFAULT_FILES, "scripts/run_hook.py": S.lines("H", 10)})
        w.m1 = w.seed({"scripts/run_hook.py": "H1\nH2\nM1-H3\n" + S.lines("H", 7, 4)}, "B")
        w.f1 = w.commit({"scripts/run_hook.py": "H1\nH2\nF1-H3\n" + S.lines("H", 7, 4)}, "fix commit")
        return _run(tmp, w)
    return H.run_kind(name, ROUTE, tmp)


def test_quick_fix_runs_the_step_exactly_once_between_its_changelog_commit_and_its_push(tmp_path):
    # covers: BO-4500d-6-iii
    # angle: reachability
    """Exactly one dispatched command runs sync_with_main.py, after the changelog commit and before
    push-and-pr; one step process issued the git calls."""
    wrapper = H.pid_wrapper(tmp_path)
    rp = _run(tmp_path, H.ab_world(tmp_path, ROUTE), wrapper=wrapper)
    H.assert_step_ran(rp)
    assert len(rp.of("step")) == 1
    changelog_at, push_at = rp.call_index("commit/changelog"), rp.call_index("push-and-pr")
    assert changelog_at is not None and push_at is not None, [c.label for c in rp.result.agent_calls]
    assert changelog_at < rp.step["call_index"] < push_at
    recorded = [r for r in H.ancestry_log(wrapper) if S.Wrapper.subcommand(r["argv"]) in H.GIT_SUBS]
    assert recorded and len({r["ppid"] for r in recorded if "sync_with_main.py" in r["anc"][0]}) == 1


def test_branch_sent_to_origin_holds_b_and_scripts_new_check(tmp_path):
    # covers: BO-4500d-6-iii
    # angle: criterion
    """Playing the push-and-pr agent's push: B is an ancestor of origin's fix/x and scripts/new_check.py is in it."""
    w = H.ab_world(tmp_path, ROUTE)
    rp = _run(tmp_path, w)
    H.assert_step_ran(rp)
    assert rp.calls_with("push-and-pr"), "quick-fix never reached its push step"
    S.git(w.ws, "push", "-u", "origin", "HEAD")
    assert S.git(w.origin, "merge-base", "--is-ancestor", w.tip(), "refs/heads/fix/x", check=False).returncode == 0
    assert "new content from B" in S.git(w.origin, "show", "fix/x:scripts/new_check.py").stdout


def test_pull_request_confirmation_after_the_push_behaves_as_before(tmp_path):
    # covers: BO-4500d-6-iii
    # angle: criterion
    """With the catch-up continuing, the not-opened and opened endings equal the endings of the same route
    with the step's dispatches scripted as continue (behaviour against behaviour), carry the pr_command,
    compare_url and pr_url through, and the push-and-pr prompt still asks the user and uses --body-file."""
    for name, push in (("not_opened", PUSH_NOT_OPENED), ("opened", PUSH_OPENED)):
        real_dir, base_dir = tmp_path / name / "real", tmp_path / name / "base"
        real = _run(real_dir, H.ab_world(real_dir, ROUTE), extra={"push-and-pr": push})
        H.assert_step_ran(real)
        base = _run(base_dir, H.ab_world(base_dir, ROUTE), extra={"push-and-pr": push}, overrides=SCRIPTED_CONTINUE)
        # The two runs use different tmp worktrees; only that per-run path is normalised.
        real_out = json.loads(json.dumps(real.result.result).replace(str(real.world.ws), "<WS>"))
        base_out = json.loads(json.dumps(base.result.result).replace(str(base.world.ws), "<WS>"))
        assert real_out == base_out, (name, real_out, base_out)
        text = real.halt_text()
        wanted = (push["pr_command"], push["compare_url"]) if name == "not_opened" else (push["pr_url"],)
        # halt_text is a JSON dump, so a value holding quotes appears there in its JSON-escaped form.
        assert all(json.dumps(x)[1:-1] in text for x in wanted), (name, text)
        prompt = str(real.calls_with("push-and-pr")[0].prompt)
        assert "--body-file" in prompt and "pull request" in prompt.lower()


def test_dirty_tracked_file_stops_before_the_push_with_policy_dirty_tree_naming_the_fix_commit(tmp_path):
    # covers: BO-4500d-6-iii
    # angle: criterion
    """notes/todo.md was modified before quick-fix started: blocked, reason_code policy_dirty_tree, the reader's
    reason, and commit_sha equal to the fix commit."""
    w, fix = _dirty_world(tmp_path)
    rp = _run(tmp_path, w, extra={"commit": {"status": "ok", "commit_sha": fix}})
    H.assert_step_ran(rp)
    assert rp.step_answer()["reason_code"] == "policy_dirty_tree"
    out = rp.result.result
    assert out.get("status") == "blocked" and out.get("reason_code") == "policy_dirty_tree", out
    assert out.get("reason") == rp.reader_decision()["reason"] and out.get("commit_sha") == fix, out


@pytest.mark.parametrize("world_name", ["dirty", "no_checks"])
def test_refused_catch_up_sends_nothing_to_origin(tmp_path, world_name):
    # covers: BO-4500d-6-iii
    # angle: criterion
    """For the dirty-tree and missing-checks worlds origin's refs are identical after the route, because the
    push-and-pr dispatch never appears."""
    w = _dirty_world(tmp_path)[0] if world_name == "dirty" else _no_checks_world(tmp_path)
    rp = _run(tmp_path, w)
    H.assert_step_ran(rp)
    assert rp.stopped() and rp.calls_with("push-and-pr") == []
    assert w.origin_refs() == rp.before["origin"]


def test_dirty_file_is_left_byte_for_byte_and_never_stashed_restored_or_committed(tmp_path):
    # covers: BO-4500d-6-iii
    # angle: criterion
    """notes/todo.md keeps its bytes; the workspace equals the one right after the step; no stash, restore,
    checkout, reset or commit call came from outside the step."""
    wrapper = H.pid_wrapper(tmp_path)
    w, _fix = _dirty_world(tmp_path)
    before = (Path(w.ws) / "notes/todo.md").read_bytes()
    rp = _run(tmp_path, w, wrapper=wrapper)
    H.assert_step_ran(rp)
    assert (Path(w.ws) / "notes/todo.md").read_bytes() == before
    assert w.snapshot() == rp.after_step and S.out(w.ws, "stash", "list") == ""
    forbidden = {"stash", "restore", "checkout", "reset", "commit"}
    outside = [r["argv"] for r in H.ancestry_log(wrapper)
               if S.Wrapper.subcommand(r["argv"]) in forbidden and not any("sync_with_main.py" in a for a in r["anc"])]
    assert outside == [], outside


def test_workspace_without_commit_checks_stops_before_the_push_naming_the_remedy(tmp_path):
    # covers: BO-4500d-6-iii
    # angle: criterion
    """No pre-commit hook installed: blocked with policy_checks_not_installed and the reader's own reason (the
    one that tells the person to ask the workspace maker again); push-and-pr is not dispatched."""
    rp = _run(tmp_path, _no_checks_world(tmp_path))
    H.assert_step_ran(rp)
    assert rp.step_answer()["reason_code"] == "policy_checks_not_installed"
    out = rp.result.result
    assert out.get("status") == "blocked" and out.get("reason_code") == "policy_checks_not_installed", out
    reason = rp.reader_decision()["reason"]
    assert reason and out.get("reason") == reason
    assert rp.calls_with("push-and-pr") == []


@pytest.mark.parametrize("name", LISTED)
def test_every_listed_reply_blocks_quick_fix_before_the_push_with_the_readers_reason(tmp_path, name):
    # covers: BO-4500d-6-iii
    # angle: discrimination
    """Wrong versions caught: drop the decision-is-continue condition; drop the step or reader dispatch
    usable-result condition; default an unrecognised reply to continue; a gate that always allows."""
    rp = _listed_run(tmp_path, name)
    H.assert_step_ran(rp)
    out = rp.result.result
    assert out.get("status") == "blocked" and rp.calls_with("push-and-pr") == [], out
    decision = rp.reader_decision()
    assert decision["decision"] != "continue" and decision["reason"], decision
    assert decision["reason"] in rp.halt_text(), "the blocked result must carry the reader's reason"
    if name == "conflict_unmerged_paths":
        assert "scripts/run_hook.py" in (out.get("conflicted_files") or []), out
    assert [c for c in rp.result.agent_calls if c.agent_type == "conflict-resolver"] == []


@pytest.mark.parametrize("name", [*LISTED, "dirty_tree", "no_checks"])
def test_stopped_catch_up_asks_no_pull_request_question_and_pushes_nothing(tmp_path, name):
    # covers: BO-4500d-6-iii
    # angle: discrimination
    """Wrong versions caught: drop the decision-is-continue condition; dispatch the push agent after a stopped
    catch-up; a gate that always allows. No push-and-pr dispatch (the pull-request question is its step 4)
    and origin's refs are unchanged."""
    if name == "dirty_tree":
        w = _dirty_world(tmp_path)[0]
        rp = _run(tmp_path, w)
    elif name == "no_checks":
        rp = _run(tmp_path, _no_checks_world(tmp_path))
    else:
        rp = _listed_run(tmp_path, name)
    H.assert_step_ran(rp)
    assert rp.stopped(), rp.result.result
    assert rp.calls_with("push-and-pr") == []
    assert rp.world.origin_refs() == rp.before["origin"]
