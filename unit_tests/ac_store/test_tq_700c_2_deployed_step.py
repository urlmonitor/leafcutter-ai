"""TQ-700c-2 reachability: the DEPLOYED run_tests.py prints the five outcomes and their counts."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700c2_support as C  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_prints_xfailed_xpassed_and_skipped_outcomes(
        shared_reference_layout, tmp_path):
    # covers: TQ-700c-2
    # angle: reachability
    """Run the deployed step as a subprocess; outcomes and counts come from its stdout, and the
    run's exit status reflects the one strict failure."""
    root = S.make_project(tmp_path / "proj", {"test_five.py": C.FIVE_TESTS})
    proc = S.run_step(shared_reference_layout, S.path_request(root, "tests/test_five.py"))
    answer = S.one_object(proc)
    tests = C.by_function(answer)
    assert {n: tests[n]["outcome"] for n in C.EXPECTED} == C.EXPECTED, tests
    assert answer.get("counts") == {
        "passed": 1, "failed": 1, "xfailed": 1, "xpassed": 1, "skipped": 1,
        **{k: v for k, v in (answer.get("counts") or {}).items()
           if k not in ("passed", "failed", "xfailed", "xpassed", "skipped")}}, answer
    assert answer["outcome"] == "failed", answer
    assert proc.returncode == S.EXIT_STATUS["failed"], proc.stderr
