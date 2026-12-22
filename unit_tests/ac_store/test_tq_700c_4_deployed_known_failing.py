"""TQ-700c-4 reachability: the DEPLOYED run_tests.py, run as a command, answers known_failing."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700c4_support as K  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_reports_known_failing_for_a_listed_failure(
        shared_reference_layout, tmp_path):
    # covers: TQ-700c-4
    # angle: reachability
    """Start at the deployed CLI: its printed answer is passed with known_failing 1 / passed 1,
    and its exit status (consumed by callers) is 0 for that run."""
    project = K.make_project(tmp_path / "listed")
    proc = S.run_step(shared_reference_layout, S.path_request(project, "tests"))
    answer = S.one_object(proc)
    assert answer["counts"]["known_failing"] == 1, answer["counts"]
    assert answer["counts"]["passed"] == 1, answer["counts"]
    assert answer["outcome"] == "passed", answer
    assert proc.returncode == S.EXIT_STATUS["passed"]
    assert K.by_name(answer)["test_known"]["outcome"] == "known_failing"
