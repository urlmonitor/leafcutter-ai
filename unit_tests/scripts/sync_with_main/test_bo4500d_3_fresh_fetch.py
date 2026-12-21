"""
MODULE: unit_tests/scripts/sync_with_main/test_bo4500d_3_fresh_fetch.py
GOAL: BO-4500d-3-i (always fetch, into the very ref the audit reads) and -3-ii (a failed fetch or a
    missing remote is a refusal, never a judgement against the old ref).
BUSINESS CONTEXT: KI-BO-20260909: `git fetch origin main` updates FETCH_HEAD, not
    refs/remotes/origin/main, when the workspace's fetch rule is narrowed, so an audit right after
    it reads an hours-old ref. Real repositories; the step runs as a subprocess.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _sync_step_support as S  # noqa: E402


def _remote_ref(w: S.World) -> str:
    return w.rev("refs/remotes/origin/main")


# ---- BO-4500d-3-i -------------------------------------------------------------------------------

def test_remote_tracking_ref_is_updated_under_a_narrowed_fetch_rule(tmp_path):
    # covers: BO-4500d-3-i
    # angle: reachability
    """Wrong versions caught: fetch origin main then compare against origin/main; depend on the fetch
    rule mapping the default branch."""
    w = S.sc_narrowed(tmp_path)
    assert _remote_ref(w) == w.m0 != w.m1
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert _remote_ref(w) == w.m1


def test_judged_against_is_m1_never_m0(tmp_path):
    # covers: BO-4500d-3-i
    # angle: discrimination
    """Wrong versions caught: fetch origin main then compare against origin/main; use the pre-fetch ref."""
    w = S.sc_narrowed(tmp_path)
    answer = w.run()
    assert answer["judged_against"] == w.m1 != w.m0
    assert answer["audit"]["compared_against"] == w.m1


def test_outcome_reflects_m1_not_a_stale_up_to_date(tmp_path):
    # covers: BO-4500d-3-i
    # angle: discrimination
    """Wrong versions caught: answer up_to_date from the stale ref; judge against the pre-fetch ref."""
    w = S.sc_narrowed(tmp_path)
    answer = w.run()
    assert answer["status"] == "merged" and answer["status"] != "up_to_date", answer.ans
    assert len(w.show("HEAD", S.CARD).splitlines()) == 43


def test_step_fetches_even_when_the_local_ref_already_matches(tmp_path):
    # covers: BO-4500d-3-i
    # angle: discrimination
    """Wrong version caught: skip the fetch when the local ref looks current."""
    w = S.World(tmp_path)
    w.m1 = w.seed({"src/b.py": "b1\n"}, "M1")
    w.fetch()
    w.commit({"src/own.py": "own\n"}, "F1")
    assert _remote_ref(w) == w.m1 == w.tip()
    wrapper = S.Wrapper(tmp_path)
    answer = w.run(wrapper=wrapper)
    assert "fetch" in wrapper.subs(), wrapper.subs()
    assert answer["judged_against"] == w.m1


# ---- BO-4500d-3-ii ------------------------------------------------------------------------------

def _contained(tmp_path) -> S.World:
    """The local origin/main is already contained in feature/x, and origin's URL leads nowhere."""
    w = S.World(tmp_path)
    w.commit({"src/own.py": "own\n"}, "F1")
    w.sh("remote", "set-url", "origin", str(tmp_path / "nonexistent.git"))
    return w


def test_failed_fetch_is_refused_quoting_the_error(tmp_path):
    # covers: BO-4500d-3-ii
    # angle: reachability
    """Wrong versions caught: ignore the fetch failure; fall back to the existing remote-tracking ref."""
    answer = _contained(tmp_path).run()
    assert answer["status"] == "refused" and answer["reason_code"] == "step_fetch_failed", answer.ans
    reason = answer["reason"].lower()
    assert "fetch" in reason and ("does not appear to be a git repository" in reason or "fatal" in reason), reason


def test_failed_fetch_is_never_up_to_date_and_judged_against_is_null(tmp_path):
    # covers: BO-4500d-3-ii
    # angle: discrimination
    """Wrong versions caught: fall back to the existing remote-tracking ref."""
    answer = _contained(tmp_path).run()
    assert answer["status"] != "up_to_date" and answer["status"] == "refused"
    assert answer["judged_against"] is None


def test_failed_fetch_leaves_ref_head_and_tree_untouched(tmp_path):
    # covers: BO-4500d-3-ii
    # angle: failure
    """The local origin/main ref, HEAD and the tree are as before; no merge was started."""
    w = _contained(tmp_path)
    before = w.snapshot()
    assert w.run()["reason_code"] == "step_fetch_failed"
    assert w.snapshot() == before and w.merge_head() is None


def test_no_origin_remote_is_refused_naming_it(tmp_path):
    # covers: BO-4500d-3-ii
    # angle: criterion
    """A missing remote is a workspace fault: a named refusal, not a crash."""
    w = S.World(tmp_path)
    w.commit({"src/own.py": "own\n"}, "F1")
    w.sh("remote", "remove", "origin")
    answer = w.run()
    assert answer["status"] == "refused" and answer["reason_code"] == "policy_no_origin_remote", answer.ans
    assert "origin" in answer["reason"] and "remote" in answer["reason"]


def test_no_origin_remote_is_never_up_to_date(tmp_path):
    # covers: BO-4500d-3-ii
    # angle: failure
    """Neither up_to_date nor merged."""
    w = S.World(tmp_path)
    w.commit({"src/own.py": "own\n"}, "F1")
    w.sh("remote", "remove", "origin")
    answer = w.run()
    assert answer["status"] not in ("up_to_date", "merged") and answer["status"] == "refused"
