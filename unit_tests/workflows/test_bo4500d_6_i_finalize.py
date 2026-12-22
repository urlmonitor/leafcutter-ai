"""
MODULE: unit_tests/workflows/test_bo4500d_6_i_finalize.py
GOAL: BO-4500d-6-i - finalize-feature's Step 2 is the shared catch-up call: a stale origin/main ref no
    longer passes for "up to date", and a refused, garbled or unrecognised answer halts Step 2.
BUSINESS CONTEXT: The old Step 2 checked ancestry before fetching (a stale ref read as already up to date)
    and defaulted a malformed reply to already_up_to_date (fail open, FIN-100h). Proved by running Step 2
    under the workflow-engine harness against real repositories with the real step and reader; the
    FIN-100h and FIN-100b behaviours that survive are re-proved here, behaviourally.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo400e3_finalize_harness as F  # noqa: E402
import _bo4500d6_support as H  # noqa: E402
import _sync_step_support as S  # noqa: E402

ROUTE = "finalize"
LATER = ("Step 3", "Step 3.5", "Step 4")
FIVE = ["empty", "not_json", "already_up_to_date", "step_fetch_failed", "policy_checks_not_installed"]
EXPECTED_REASON = {"empty": "unrecognised_step_status", "not_json": "unrecognised_step_status",
                   "already_up_to_date": "unrecognised_step_status", "step_fetch_failed": "step_refused",
                   "policy_checks_not_installed": "step_refused"}
FINALIZE_PATH = "templates/workflows-js/finalize-feature.js"


def _payload(rp: H.Replay) -> dict:
    assert isinstance(rp.result.result, dict), f"the route returned no payload: {rp.result.result!r}"
    return rp.result.result


def _later_calls(rp: H.Replay) -> list:
    return [c for c in rp.result.agent_calls if (c.phase_name or "").startswith(LATER)]


def _run(tmp, world: S.World, **kw) -> H.Replay:
    return H.replay(ROUTE, world, H.install_for(tmp), tmp, **kw)


def _five(tmp_path, name: str) -> H.Replay:
    if name in H.STAND_IN_TEXT:
        return H.run_kind(name, ROUTE, tmp_path)
    if name == "step_fetch_failed":
        wrapper = S.Wrapper(tmp_path, rules=[{"sub": ["fetch"], "action": "fail"}])
        return _run(tmp_path, H.ab_world(tmp_path, ROUTE), wrapper=wrapper)
    w = S.World(tmp_path, hook=None)
    w.m1 = w.seed({H.NEW_FILE[ROUTE]: "new content from B\n"}, "B")
    w.commit({"src/own.py": "own\n"}, "lane work")
    return _run(tmp_path, w)


def _conflict_world(tmp) -> S.World:
    files = {**S.DEFAULT_FILES, "src/app.py": S.lines("L", 10), "docs/guide.md": "g1\ng2\n"}
    w = S.World(tmp, files=files)
    w.m1 = w.seed({"src/app.py": "L1\nL2\nM1-L3\n" + S.lines("L", 7, 4), "docs/guide.md": "M1-g1\ng2\n",
                   "src/new.py": "new\n"}, "M1")
    w.f1 = w.commit({"src/app.py": "L1\nL2\nF1-L3\n" + S.lines("L", 7, 4), "docs/guide.md": "F1-g1\ng2\n"}, "F1")
    return w


def _lossy_world_12(tmp) -> S.World:
    w = S.World(tmp, files={**S.DEFAULT_FILES, FINALIZE_PATH: "c1\n"})
    w.m1 = w.seed({FINALIZE_PATH: S.lines("c", 13)}, "M1")
    w.f1 = w.commit({"src/own.py": "own\n"}, "F1")
    w.lossy_merge = w.merge_in({FINALIZE_PATH: "c1\n"}, "earlier lossy merge")
    w.m2 = w.seed({"src/d.py": "d2\n"}, "M2")
    return w


def test_stale_origin_ref_is_not_recorded_as_skipped_up_to_date(tmp_path):
    # covers: BO-4500d-6-i
    # angle: discrimination
    """The workspace origin/main ref is still A, an ancestor of HEAD. Wrong versions caught: revert the fix;
    check ancestry against the stale origin/main ref before fetching; skip Step 2 whenever the local
    origin/main ref is an ancestor of HEAD."""
    w = H.ab_world(tmp_path, ROUTE)
    assert w.rev("refs/remotes/origin/main") == w.m0 and w.m0 in w.commits()
    rp = _run(tmp_path, w)
    H.assert_step_ran(rp)
    payload = _payload(rp)
    assert not [s for s in payload.get("skipped_steps", []) if s.get("step") == 2], payload.get("skipped_steps")
    assert not [o for o in payload.get("step_outcomes", []) if "Step 2" in o.get("step", "") and "skipped" in o.get("outcome", "")]
    assert len(w.parents("HEAD")) == 2, "the branch must have caught up with B"


def test_finalize_step_2_is_reachable_and_merges_against_the_fetched_tip(tmp_path):
    # covers: BO-4500d-6-i
    # angle: reachability
    """The second Step 2 dispatch is sync_with_main_answer.py --reply-file; its real output is continue with
    judged_against equal to B and merge_sha equal to the workspace HEAD."""
    w = H.ab_world(tmp_path, ROUTE)
    rp = _run(tmp_path, w)
    H.assert_step_ran(rp)
    assert "--reply-file" in rp.reader["command"] and rp.reader["call_index"] > rp.step["call_index"]
    decision = json.loads(rp.reader["reply"]["stdout"])
    assert decision["decision"] == "continue", decision
    assert decision["payload"]["judged_against"] == w.tip()
    assert decision["payload"]["merge_sha"] == w.head()


def test_step_3_tests_run_on_a_tree_holding_the_new_guard_test(tmp_path):
    # covers: BO-4500d-6-i
    # covers: FIN-100f-2
    # angle: criterion
    """Step 3's dispatches come after the reader's, and the workspace tree holds tests/test_new_guard.py."""
    w = H.ab_world(tmp_path, ROUTE)
    rp = _run(tmp_path, w)
    H.assert_step_ran(rp)
    step3 = [c for c in rp.result.agent_calls if c.phase_name == "Step 3"]
    assert step3, [(c.label, c.phase_name) for c in rp.result.agent_calls]
    assert min(c.call_index for c in step3) > rp.reader["call_index"]
    assert (Path(w.ws) / "tests/test_new_guard.py").is_file()
    assert "new content from B" in w.show("HEAD", "tests/test_new_guard.py")


def test_branch_head_pushed_before_step_4_has_b_as_an_ancestor(tmp_path):
    # covers: BO-4500d-6-i
    # angle: criterion
    """The pre-Step-4 push is a prose agent, so the test plays it (git push of the branch head the route left
    in the workspace) and reads origin: B must be an ancestor of origin's feature/x. The push is simulated:
    this proves the head the route leaves behind carries B, not the agent's own behaviour."""
    w = H.ab_world(tmp_path, ROUTE)
    nothing_to_close = {"outcome": "nothing_to_close", "reason_code": "no_records_changed", "records": []}
    rp = _run(tmp_path, w, extra={F.DERIVE: F.runner_reply(nothing_to_close)})
    H.assert_step_ran(rp)
    assert rp.calls_with("pre-step-4-sync-check"), [c.label for c in rp.result.agent_calls]
    S.git(w.ws, "push", "origin", w.branch)
    proc = S.git(w.origin, "merge-base", "--is-ancestor", w.tip(), f"refs/heads/{w.branch}", check=False)
    assert proc.returncode == 0, "origin's feature branch does not hold B after the route's catch-up"


def test_up_to_date_answer_is_judged_against_the_fresh_tip(tmp_path):
    # covers: BO-4500d-6-i
    # angle: criterion
    """Origin at B and the branch already holds B: continue, judged_against B, merge_sha null."""
    w = S.sc_up_to_date(tmp_path, stale_ref=False)
    rp = _run(tmp_path, w)
    H.assert_step_ran(rp)
    decision = json.loads(rp.reader["reply"]["stdout"])
    assert decision["decision"] == "continue" and decision["payload"]["judged_against"] == w.tip()
    assert decision["payload"]["merge_sha"] is None


def test_up_to_date_is_recorded_as_one_skipped_step_and_adds_no_commit(tmp_path):
    # covers: BO-4500d-6-i
    # angle: criterion
    """One skipped_steps entry for step 2 with the reason, exactly one 'Step 2 of 9' outcome beginning
    'skipped:', step 2 not in completed_steps, and the branch gains no commit."""
    w = S.sc_up_to_date(tmp_path, stale_ref=False)
    commits, head = w.commits(), w.head()
    rp = _run(tmp_path, w)
    H.assert_step_ran(rp)
    payload = _payload(rp)
    skipped = [s for s in payload.get("skipped_steps", []) if s.get("step") == 2]
    assert len(skipped) == 1 and "already up to date with origin/main" in skipped[0]["reason"], skipped
    outcomes = [o for o in payload.get("step_outcomes", []) if o.get("step", "").startswith("Step 2 of 9")]
    assert len(outcomes) == 1 and outcomes[0]["outcome"].startswith("skipped:"), outcomes
    assert 2 not in payload.get("completed_steps", [])
    assert w.commits() == commits and w.head() == head


@pytest.mark.parametrize("name", FIVE)
def test_refused_and_unrecognised_replies_halt_step_2_with_the_readers_reason(tmp_path, name):
    # covers: BO-4500d-6-i
    # covers: FIN-100h
    # angle: discrimination
    """Wrong versions caught: revert the fix; default an unrecognised reply to already_up_to_date; map the
    reader's stop decision to continue; report every halt as step_refused."""
    rp = _five(tmp_path, name)
    H.assert_step_ran(rp)
    payload = _payload(rp)
    assert payload.get("status") == "halted" and payload.get("halted_at_step") == 2, payload
    assert payload.get("reason") == EXPECTED_REASON[name], payload
    reason = rp.reader_decision()["reason"]
    assert reason and reason in rp.halt_text(), "the halt must carry the reader's reason"


@pytest.mark.parametrize("name", FIVE)
def test_halted_step_2_runs_no_tests_merges_no_pr_and_leaves_origin_feature_branch_alone(tmp_path, name):
    # covers: BO-4500d-6-i
    # covers: FIN-100h
    # angle: discrimination
    """Wrong versions caught: revert the fix; drop the decision-is-continue condition; drop the step or reader
    dispatch usable-result condition; a gate that always allows."""
    rp = _five(tmp_path, name)
    H.assert_step_ran(rp)
    assert _payload(rp).get("status") == "halted"
    assert _later_calls(rp) == []
    after = {c.label for c in rp.result.agent_calls if c.call_index > rp.reader["call_index"]}
    assert after <= {"cleanup-baseline-worktree"}, after
    assert rp.world.origin_refs() == rp.before["origin"]


def test_conflict_halts_step_2_with_merge_conflict_naming_both_files(tmp_path):
    # covers: BO-4500d-6-i
    # angle: criterion
    """The halt has reason merge_conflict at step 2 and names src/app.py and docs/guide.md."""
    rp = _run(tmp_path, _conflict_world(tmp_path))
    H.assert_step_ran(rp)
    payload = _payload(rp)
    assert payload.get("status") == "halted" and payload.get("halted_at_step") == 2
    assert payload.get("reason") == "merge_conflict", payload
    answer = rp.step_answer()
    assert answer["conflicted_files"] == ["docs/guide.md", "src/app.py"]
    for f in answer["conflicted_files"]:
        assert f in rp.halt_text()


def test_conflict_halt_leaves_the_merge_in_progress_and_never_reaches_the_merge_reset(tmp_path):
    # covers: BO-4500d-6-i
    # angle: discrimination
    """Wrong versions caught: revert the fix; abort the merge when the step answers conflict; continue to
    Step 3.5 after a merge_conflict halt."""
    wrapper = H.pid_wrapper(tmp_path)
    w = _conflict_world(tmp_path)
    rp = _run(tmp_path, w, wrapper=wrapper)
    H.assert_step_ran(rp)
    assert w.merge_head() is not None and w.unmerged() == ["docs/guide.md", "src/app.py"]
    assert not [c for c in rp.result.agent_calls if c.phase_name == "Step 3.5"]
    aborts = [r for r in H.ancestry_log(wrapper) if S.Wrapper.subcommand(r["argv"]) == "merge" and "--abort" in r["argv"]]
    assert aborts == []


def test_rerun_after_resolving_reaches_step_2_and_the_second_call_records_the_merge(tmp_path):
    # covers: BO-4500d-6-i
    # angle: criterion
    """The halt names the workspace and the re-run that hands it in; after a person resolves and stages both
    files, that re-run's step call records the merge (decision continue, two parents, MERGE_HEAD gone)."""
    w = _conflict_world(tmp_path)
    step = H.install_for(tmp_path)
    first = H.replay(ROUTE, w, step, tmp_path)
    H.assert_step_ran(first)
    text = first.halt_text()
    # presence-only: `text` is the halt payload the route returned at run time, not the JS source
    assert str(w.ws) in text and "worktree_path" in text, "the halt must name the workspace and the re-run invocation"
    w.write({"src/app.py": "L1\nL2\nM1-L3\nF1-L3\n" + S.lines("L", 7, 4), "docs/guide.md": "M1-g1\nF1-g1\ng2\n"})
    w.stage("src/app.py", "docs/guide.md")
    second = H.replay(ROUTE, w, step, tmp_path / "rerun", args={"worktree_path": str(w.ws)})
    H.assert_step_ran(second)
    decision = json.loads(second.reader["reply"]["stdout"])
    assert decision["decision"] == "continue" and decision["payload"]["merge_sha"] == w.head(), decision
    assert len(w.parents("HEAD")) == 2 and w.merge_head() is None


def test_deletions_found_halts_step_2_naming_the_file_and_the_count_12(tmp_path):
    # covers: BO-4500d-6-i
    # angle: criterion
    """The halt names templates/workflows-js/finalize-feature.js and 12, both taken from the real answer."""
    rp = _run(tmp_path, _lossy_world_12(tmp_path))
    H.assert_step_ran(rp)
    answer = rp.step_answer()
    assert answer["status"] == "deletions_found" and answer["deleted_shared_content"], answer
    entry = answer["deleted_shared_content"][0]
    assert entry["path"] == FINALIZE_PATH and entry["deleted_lines"] == 12, entry
    payload = _payload(rp)
    assert payload.get("status") == "halted" and payload.get("halted_at_step") == 2
    assert FINALIZE_PATH in rp.halt_text() and "12" in rp.halt_text()


def test_deletions_halt_runs_no_tests_and_merges_no_pr(tmp_path):
    # covers: BO-4500d-6-i
    # angle: discrimination
    """Wrong versions caught: revert the fix; drop the decision-is-continue condition; a gate that always allows."""
    rp = _run(tmp_path, _lossy_world_12(tmp_path))
    H.assert_step_ran(rp)
    assert _payload(rp).get("status") == "halted"
    assert _later_calls(rp) == [] and not rp.calls_with("step-4-merge-pr")
    assert rp.world.snapshot() == rp.after_step
