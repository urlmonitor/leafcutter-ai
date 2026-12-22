"""TQ-700d-3-i: a requested refresh rebuilds a stale copy; a failed refresh refuses the run."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700d3_support as T  # noqa: E402


@pytest.fixture
def ws(tmp_path):
    return T.private_workspace(tmp_path)


@pytest.mark.shared_layout_mutator
def test_refresh_request_rebuilds_the_copy_and_the_changed_source_test_passes(ws):
    # covers: TQ-700d-3-i
    # angle: criterion
    """fx_mod now returns 2, the copy is stale, and test_fx_value asserts 2."""
    T.change_source_keeping_old_time(ws)
    answer = T.answer_of(T.run_source_step(ws, T.NEW_REL, T.REFRESH_FLAG))
    assert answer["layout"] == "rebuilt", answer
    by_name = {t["nodeid"].split("::")[-1]: t["outcome"] for t in answer["tests"]}
    assert by_name == {"test_fx_value": "passed"}, answer
    assert answer["outcome"] == "passed", answer
    # only the workspace's own copy was rebuilt, never the package checkout's install
    assert T.prepared_file(ws, "fx_mod.py").read_text(encoding="utf-8") == T.FX_MOD_CHANGED
    assert not (T.REPO_ROOT / ".leafcutter" / "scripts" / "fx_mod.py").exists()


@pytest.mark.shared_layout_mutator
def test_failed_refresh_is_error_layout_refresh_failed_with_verbatim_error_and_no_test_run(ws):
    # covers: TQ-700d-3-i
    # angle: discrimination
    """Wrong versions caught: falling through to the old copy, summarising the error, always allowing."""
    T.change_source_keeping_old_time(ws)
    T.break_build(ws)
    proc = T.run_source_step(ws, T.NEW_REL, T.REFRESH_FLAG)
    answer = T.answer_of(proc)
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "layout_refresh_failed", answer
    assert answer["layout"] == "refused", answer
    assert T.BOOM_MARKER in T.without_tests(answer), "the build's error text is not in the answer verbatim"
    assert T.BOOM_MARKER in str(answer["cause"]), answer
    assert not T.ran(ws, "ran_new.txt"), "a test ran after the refresh failed"
    assert answer["tests"] == [] and answer["exit_code"] is None, answer
    assert proc.returncode == T.S.EXIT_STATUS["error"]


@pytest.mark.shared_layout_mutator
def test_refresh_request_is_reachable_from_the_deployed_step(ws):
    # covers: TQ-700d-3-i
    # angle: reachability
    """Run the deployed run_tests.py with the refresh request; stdout says rebuilt and the test passed."""
    T.change_source_keeping_old_time(ws)
    proc = T.run_deployed_step(ws, T.NEW_REL, T.REFRESH_FLAG)
    answer = T.answer_of(proc)
    assert answer["layout"] == "rebuilt", answer
    assert answer["outcome"] == "passed", answer
    assert proc.returncode == 0
    assert T.ran(ws, "ran_new.txt")
