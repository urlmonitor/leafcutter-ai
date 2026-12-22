"""TQ-700c-3 reachability: the DEPLOYED run_tests.py prints covers with work_status per test."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700c3_support as C  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_prints_covers_with_work_status(shared_reference_layout, tmp_path):
    # covers: TQ-700c-3
    # angle: reachability
    """Run the deployed step as a subprocess against a fixture store; the covers entries come from
    its stdout and the failed outcome of test_both is what the exit status reflects."""
    root = S.make_project(tmp_path / "proj", {"test_both.py": C.both_and_plain_source()})
    store = C.write_store(tmp_path, {C.TODO_ID: "todo", C.DONE_ID: "done"})
    proc = S.run_step(shared_reference_layout,
                      S.path_request(root, "tests/test_both.py", "--ac-root", str(store)))
    answer = S.one_object(proc)
    tests = C.by_function(answer)
    assert tests["test_both"]["covers"] == [
        {"ac_id": C.TODO_ID, "work_status": "todo"},
        {"ac_id": C.DONE_ID, "work_status": "done"},
    ], tests["test_both"]
    assert tests["test_plain"]["covers"] == [], tests["test_plain"]
    assert tests["test_both"]["outcome"] == "failed", tests["test_both"]
    assert answer["outcome"] == "failed", answer
    assert proc.returncode == S.EXIT_STATUS["failed"], proc.stderr
