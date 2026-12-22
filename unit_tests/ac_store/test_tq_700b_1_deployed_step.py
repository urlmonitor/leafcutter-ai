"""TQ-700b-1: the DEPLOYED step compares two runs and prints one comparison answer.

Runs ``run_tests.py`` from the shared reference layout as a subprocess for a before-and-after
request (``--compare-base REF``) over a real git project, and reads the printed answer.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_AC_STORE_TESTS = Path(__file__).resolve().parents[1] / "ac_store"
sys.path.insert(0, str(_AC_STORE_TESTS))

import _tq700b1_support as S  # noqa: E402
import _tq700g1_support as G  # noqa: E402

_FILE = "tests/test_cmp.py"


@pytest.mark.shared_layout_reader
def test_deployed_step_compares_two_runs_and_prints_one_comparison_answer(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-1
    # angle: reachability
    """t1 newly_failing, t2 already_failing, t3 fixed, t4 absent_at_base, t5 unchanged_passing in
    the printed answer; both embedded run answers are complete; the exit status is consumed from
    the comparison's own outcome (a failing comparison does not exit 0)."""
    root = tmp_path / "proj"
    sha = S.git_project(root, {"test_cmp.py": S.CMP_PASS_BASE}, {"test_cmp.py": S.CMP_CURRENT})
    answer, status = S.compare_via_step(shared_reference_layout, root, sha, _FILE)
    assert answer["comparable"] is True, (answer.get("reason"), answer.get("differing"))
    sorted_by = S.by_node(answer)
    assert {k.split("::")[1]: v["category"] for k, v in sorted_by.items()} == {
        "test_t1": "newly_failing", "test_t2": "already_failing", "test_t3": "fixed",
        "test_t4": "absent_at_base", "test_t5": "unchanged_passing"}
    for side in ("base", "current"):
        assert not [f for f in G.RUN_FIELDS if f not in answer[side]], side
    assert answer["base"]["run_id"] != answer["current"]["run_id"]
    assert answer["outcome"] in G.OUTCOMES
    assert status == G.EXIT_STATUS[answer["outcome"]], (status, answer["outcome"])
    assert status != 0 or answer["outcome"] == "passed"
