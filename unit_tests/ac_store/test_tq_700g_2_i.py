"""TQ-700g-2-i: every parametrised case is reported on its own, not just the first match.

Regression check for KI-ACS-20260925-done-proof-parametrised-first-match (catalog DC-3): runs the
DEPLOYED step (shared reference layout) on test_cases with ids "first", "with space", "é-2".
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g2_support as G  # noqa: E402

CASE_IDS = ["first", "with space", "é-2"]


def _answer(layout: Path, tmp_path: Path) -> dict:
    root = G.project(tmp_path, "test_cases.py", G.CASES)
    answer, _ = G.run(layout, root, "tests/test_cases.py")
    return answer


@pytest.mark.shared_layout_reader
def test_parametrised_test_gives_three_entries_with_exact_case_ids(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-2-i
    # angle: boundary
    """Three entries, case ids exactly as pytest names them (space and non-ASCII included)."""
    entries = G.by_function(_answer(shared_reference_layout, tmp_path), "test_cases")
    assert len(entries) == 3, entries
    assert sorted(e["case_id"] for e in entries) == sorted(CASE_IDS), entries
    assert len({e["nodeid"] for e in entries}) == 3, entries


@pytest.mark.shared_layout_reader
def test_only_the_with_space_case_is_failed(shared_reference_layout, tmp_path):
    # covers: TQ-700g-2-i
    # angle: discrimination
    """Exact outcome per case: only "with space" failed. Catches a first-match reader (one entry)."""
    entries = G.by_function(_answer(shared_reference_layout, tmp_path), "test_cases")
    assert {e["case_id"]: e["outcome"] for e in entries} == {
        "first": "passed", "with space": "failed", "é-2": "passed"}, entries


@pytest.mark.shared_layout_reader
def test_no_single_entry_summarises_test_cases_as_a_whole(shared_reference_layout, tmp_path):
    # covers: TQ-700g-2-i
    # angle: boundary
    """No entry is keyed by the bare function; every nodeid of test_cases carries a case id."""
    answer = _answer(shared_reference_layout, tmp_path)
    tests = G.tests_of(answer)
    assert len(tests) == 3, tests
    for entry in tests:
        assert not entry["nodeid"].endswith("::test_cases"), entry
        assert entry["case_id"] is not None, entry
        assert entry["nodeid"].endswith(f"[{entry['case_id']}]"), entry


@pytest.mark.shared_layout_reader
def test_regression_ki_acs_20260925_done_proof_parametrised_first_match(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-2-i
    # angle: discrimination
    """A failing later case is never hidden behind a passing first case (runs the step itself)."""
    answer = _answer(shared_reference_layout, tmp_path)
    entries = G.by_function(answer, "test_cases")
    first_match = entries[0] if entries else None
    assert first_match is not None and first_match["outcome"] == "passed", entries
    assert answer["outcome"] == "failed", answer
    failed = [e for e in entries if e["outcome"] == "failed"]
    assert [e["case_id"] for e in failed] == ["with space"], entries
    assert G.every_case_covering_passed(answer, "TQ-700g-2-i") is False, entries


@pytest.mark.shared_layout_reader
def test_step_cli_reports_every_parametrised_case(shared_reference_layout, tmp_path):
    # covers: TQ-700g-2-i
    # angle: reachability
    """The deployed step, run as a subprocess, prints the three entries and exits 1 on the failure."""
    answer, proc = G.run(shared_reference_layout, G.project(tmp_path, "test_cases.py", G.CASES),
                         "tests/test_cases.py")
    assert proc.returncode == 1, proc.returncode
    assert sorted(e["case_id"] for e in G.by_function(answer, "test_cases")) == sorted(CASE_IDS)
