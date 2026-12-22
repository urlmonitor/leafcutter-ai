"""TQ-700c-2: expected failures, unexpected passes and skips are reported as themselves.

Each test drives the DEPLOYED ``run_tests.py`` (shared reference layout) as a subprocess.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700c2_support as C  # noqa: E402


@pytest.mark.shared_layout_reader
def test_each_expected_failure_unexpected_pass_and_skip_has_its_own_outcome(
        shared_reference_layout, tmp_path):
    # covers: TQ-700c-2
    # angle: criterion
    """t_xf xfailed, t_xp xpassed, t_xs failed with pytest's strict message, t_sk skipped
    with reason "needs db", t_ok passed."""
    answer = C.run_five(shared_reference_layout, tmp_path)
    tests = C.by_function(answer)
    assert {name: tests[name]["outcome"] for name in C.EXPECTED} == C.EXPECTED, tests
    assert "XPASS(strict)" in (tests["test_t_xs"]["message"] or ""), tests["test_t_xs"]
    assert "needs db" in (tests["test_t_sk"]["message"] or ""), tests["test_t_sk"]


@pytest.mark.shared_layout_reader
def test_no_xfailed_or_xpassed_test_is_reported_as_passed_or_failed(
        shared_reference_layout, tmp_path):
    # covers: TQ-700c-2
    # angle: boundary
    """t_xf and t_xp carry only their own outcome and are in neither the passed nor failed set."""
    answer = C.run_five(shared_reference_layout, tmp_path)
    tests = C.by_function(answer)
    passed = {n for n, t in tests.items() if t["outcome"] == "passed"}
    failed = {n for n, t in tests.items() if t["outcome"] == "failed"}
    assert passed == {"test_t_ok"}, passed
    assert failed == {"test_t_xs"}, failed
    assert tests["test_t_xf"]["outcome"] == "xfailed"
    assert tests["test_t_xp"]["outcome"] == "xpassed"


@pytest.mark.shared_layout_reader
def test_answer_counts_one_of_each_outcome(shared_reference_layout, tmp_path):
    # covers: TQ-700c-2
    # angle: criterion
    """The answer's counts are passed 1, failed 1, xfailed 1, xpassed 1 and skipped 1."""
    answer = C.run_five(shared_reference_layout, tmp_path)
    counts = answer.get("counts")
    assert isinstance(counts, dict), answer
    assert {k: counts.get(k) for k in ("passed", "failed", "xfailed", "xpassed", "skipped")} == {
        "passed": 1, "failed": 1, "xfailed": 1, "xpassed": 1, "skipped": 1}, counts


@pytest.mark.shared_layout_reader
def test_answer_carries_no_red_or_green_verdict_field(shared_reference_layout, tmp_path):
    # covers: TQ-700c-2
    # angle: discrimination
    """No run or per-test key is named or valued red or green. Control: the answer must carry
    counts, so an answer with no counts at all cannot pass this test by being empty of fields."""
    answer = C.run_five(shared_reference_layout, tmp_path)
    assert "counts" in answer, answer
    verdicts = {"red", "green"}

    def walk(value, path):
        if isinstance(value, dict):
            for key, inner in value.items():
                assert str(key).lower() not in verdicts, (path, key)
                walk(inner, f"{path}.{key}")
        elif isinstance(value, list):
            for i, inner in enumerate(value):
                walk(inner, f"{path}[{i}]")
        elif isinstance(value, str):
            assert value.lower() not in verdicts, (path, value)

    walk(answer, "answer")
