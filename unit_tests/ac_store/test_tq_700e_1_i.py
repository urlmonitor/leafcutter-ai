"""TQ-700e-1-i: a run in which every collected test was skipped checked nothing, and says so.

Each test drives the DEPLOYED test-run step from the shared reference layout as a subprocess; the
command line it accepts is documented in ``_tq700g1_support``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402

_SKIP_REASONS = ("skip-reason-alpha", "skip-reason-beta", "skip-reason-gamma")


def _skipped_test(index: int, reason: str) -> str:
    return f"@pytest.mark.skip(reason={reason!r})\ndef test_skipped_{index}():\n    pass\n"


_ALL_SKIPPED = "import pytest\n\n\n" + "\n\n".join(
    _skipped_test(i, r) for i, r in enumerate(_SKIP_REASONS)) + "\n"

_TWO_SKIPPED_ONE_PASSING = (
    "import pytest\n\n\n"
    + _skipped_test(0, _SKIP_REASONS[0]) + "\n\n"
    + _skipped_test(1, _SKIP_REASONS[1]) + "\n\n"
    + "def test_passing():\n    assert 1 + 1 == 2\n")


def _answer(layout: Path, args: list[str]):
    proc = S.run_step(layout, args)
    return S.one_object(proc), proc


def _all_skipped_request(tmp_path: Path) -> list[str]:
    root = S.make_project(tmp_path / "proj", {"test_all_skipped.py": _ALL_SKIPPED})
    return S.path_request(root, "tests/test_all_skipped.py")


@pytest.mark.shared_layout_reader
def test_all_skipped_run_is_error_nothing_ran_with_three_skipped_entries(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-1-i
    # angle: discrimination
    """Three skipped tests: error / nothing_ran, collected 3, each listed skipped with its reason.

    Wrong versions caught: the every-collected-test-skipped condition dropped (the run is read
    as passed from pytest's exit code 0); an all-skipped run reported passed; the skip reason
    left off the per-test entries.
    """
    answer, proc = _answer(shared_reference_layout, _all_skipped_request(tmp_path))
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "nothing_ran", answer
    assert answer["collected"] == 3, answer
    assert proc.returncode == S.EXIT_STATUS["error"]
    skipped = [t for t in answer["tests"] if t["outcome"] == "skipped"]
    assert len(skipped) == 3, answer["tests"]
    assert len(answer["tests"]) == 3, answer["tests"]
    for reason in _SKIP_REASONS:
        owners = [t for t in skipped if reason in json.dumps(t)]
        assert len(owners) == 1, (reason, answer["tests"])


@pytest.mark.shared_layout_reader
def test_two_skipped_and_one_passing_is_passed_with_counts(shared_reference_layout, tmp_path):
    # covers: TQ-700e-1-i
    # angle: boundary
    """Two skipped plus one passing test is passed, with passed 1 and skipped 2 counted.

    Control row for the all-skipped rule: a rule that errors on any skip would fail here.
    """
    root = S.make_project(tmp_path / "proj", {"test_mixed.py": _TWO_SKIPPED_ONE_PASSING})
    answer, proc = _answer(shared_reference_layout, S.path_request(root, "tests/test_mixed.py"))
    assert answer["outcome"] == "passed", answer
    assert answer["reason"] is None, answer
    assert proc.returncode == S.EXIT_STATUS["passed"]
    by_outcome: dict[str, int] = {}
    for test in answer["tests"]:
        by_outcome[test["outcome"]] = by_outcome.get(test["outcome"], 0) + 1
    assert by_outcome == {"passed": 1, "skipped": 2}, answer["tests"]
    if "counts" in answer:
        assert answer["counts"]["passed"] == 1 and answer["counts"]["skipped"] == 2, answer


@pytest.mark.shared_layout_reader
def test_empty_selection_and_nothing_ran_reasons_are_never_swapped(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-1-i
    # angle: boundary
    """Nothing in scope is empty_selection; tests in scope with none run is nothing_ran."""
    layout = shared_reference_layout
    empty_root = S.make_project(tmp_path / "empty", {"test_none.py": S.NO_TESTS})
    empty, _ = _answer(layout, S.path_request(empty_root, "tests/test_none.py"))
    assert empty["outcome"] == "error" and empty["reason"] == "empty_selection", empty
    assert empty["collected"] == 0, empty

    skipped, _ = _answer(layout, _all_skipped_request(tmp_path))
    assert skipped["outcome"] == "error" and skipped["reason"] == "nothing_ran", skipped
    assert skipped["collected"] > 0, skipped

    assert empty["reason"] != skipped["reason"]


@pytest.mark.shared_layout_reader
def test_step_cli_reports_nothing_ran_for_an_all_skipped_file(shared_reference_layout, tmp_path):
    # covers: TQ-700e-1-i
    # angle: reachability
    """Run the deployed run_tests.py as a subprocess on the all-skipped file.

    The outcome is read from stdout and from the process exit status, which a caller branches on.
    """
    proc = S.run_step(shared_reference_layout, _all_skipped_request(tmp_path))
    answer = S.one_object(proc)
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "nothing_ran", answer
    assert answer["collected"] == 3, answer
    assert proc.returncode == S.EXIT_STATUS["error"]
    assert proc.returncode != 0
