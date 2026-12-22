"""
MODULE: unit_tests/scripts/open_pr/review/test_bo4500c_4_i_probe_failed.py
GOAL: BO-4500c-4-i - a review look-up that fails, or exits 0 printing something other than the list of
    reviews it asked for, is failed + step_probe_failed and never read as "no review" (so no second
    review is created); only a well-formed empty list lets the step create one. The REAL step runs as
    a subprocess against the stateful fake gh of _bo4500c_4_support.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the shared open_pr support modules
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_4_support as F  # noqa: E402
import _bo4500c_support as S  # noqa: E402

BAD_GATEWAY = "HTTP 502: Bad Gateway\n"


def _bad_gateway(tmp_path: Path, name: str = "w") -> S.World:
    return F.rich_world(tmp_path, name, existing_prs=[T.review(42)], list_error=BAD_GATEWAY)


def _non_list_worlds(tmp_path: Path) -> list[S.World]:
    """Look-ups that exit 0: a greeting, a JSON object, and a list whose element lacks baseRefName."""
    incomplete = {"number": 42, "url": "https://github.com/octo/demo/pull/42", "headRefName": S.BRANCH,
                  "state": "OPEN"}
    texts = ["Welcome to GitHub CLI!\n", json.dumps(T.review(42)), json.dumps([incomplete])]
    return [F.rich_world(tmp_path, f"raw{i}", list_raw=text) for i, text in enumerate(texts)]


def test_failed_lookup_is_failed_probe_failed_with_output_in_detail(tmp_path):
    # covers: BO-4500c-4-i
    # angle: discrimination
    # catches: a step that reads a failed look-up as "no review" (finalize's earlier default) and goes on to create.
    ans = S.run_answer(_bad_gateway(tmp_path))
    assert (ans["status"], ans["reason_code"]) == ("failed", "step_probe_failed"), ans
    assert "HTTP 502: Bad Gateway" in ans["detail"], ans


def test_failed_lookup_creates_no_duplicate_review(tmp_path):
    # covers: BO-4500c-4-i
    # angle: discrimination
    # catches: a step that creates a review after a failed look-up, leaving two open reviews for the branch.
    world = _bad_gateway(tmp_path)
    ans = S.run_answer(world)
    assert ans["status"] == "failed", ans
    state = world.state()
    assert [p["number"] for p in state["existing_prs"] if p["headRefName"] == S.BRANCH] == [42]
    assert state["created"] == []
    assert T.creations(world) == []


def test_non_list_lookup_text_on_exit_zero_is_failed_probe_failed(tmp_path):
    # covers: BO-4500c-4-i
    # angle: discrimination
    # catches: a step that takes unreadable or incomplete look-up output for "nothing found" (or for step_gh_output_unreadable).
    for world in _non_list_worlds(tmp_path):
        ans = S.run_answer(world)
        assert (ans["status"], ans["reason_code"]) == ("failed", "step_probe_failed"), (world.state(), ans)


def test_non_list_lookup_text_creates_no_review(tmp_path):
    # covers: BO-4500c-4-i
    # angle: discrimination
    # catches: a step that creates a review (CLI or REST) when the look-up printed something it cannot read.
    for world in _non_list_worlds(tmp_path):
        ans = S.run_answer(world)
        assert ans["status"] == "failed", ans
        assert T.creations(world) == []
        assert world.state()["created"] == []
        assert "create" not in world.kinds()


def test_only_a_well_formed_empty_list_permits_creation(tmp_path):
    # covers: BO-4500c-4-i
    # angle: criterion
    # catches: a step so strict that it never creates (the permitted path must stay reachable), or that creates twice.
    world = F.rich_world(tmp_path)
    ans = S.run_answer(world)
    assert ans["status"] == "opened", ans
    assert len(T.creations(world)) == 1
    assert len(world.state()["created"]) == 1


def test_open_pr_cli_never_duplicates_on_a_bad_gateway_end_to_end(tmp_path):
    # covers: BO-4500c-4-i
    # angle: reachability
    # catches: a step whose command-line entry still creates a review (or exits 0) after a 502 look-up.
    world = _bad_gateway(tmp_path)
    result = world.run()
    ans = S.answer_of(result)
    assert result.returncode == 1, (result.stdout, result.stderr)
    assert (ans["status"], ans["reason_code"]) == ("failed", "step_probe_failed"), ans
    assert "HTTP 502: Bad Gateway" in ans["detail"]
    state = world.state()
    assert state["created"] == [] and [p["number"] for p in state["existing_prs"]] == [42]
    assert T.creations(world) == []
