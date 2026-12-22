"""TQ-700b-1-iii: a comparison given an absolute path runs the base checkout's own copy of the test.

Every test drives the DEPLOYED step from the shared reference layout as a subprocess, on a real
two-commit git project: tests/test_p.py passes at the base commit and fails in the current tree.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700b1_support as S  # noqa: E402
import _tq700g1_support as G  # noqa: E402

BASE_BODY = "def test_p():\n    assert True\n"
CURRENT_BODY = "def test_p():\n    assert False\n"
NODE = "tests/test_p.py::test_p"


@pytest.mark.shared_layout_reader
def test_absolute_path_selection_compares_against_the_base_checkouts_copy(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-1-iii
    # angle: discrimination
    """Absolute and relative spellings of one selection must give the same newly_failing answer.

    Wrong versions caught: the fix reverted (absolute path handed unchanged to the base run, which
    then runs the current tree's failing copy and sorts the test absent_at_base), and a fix that
    breaks the relative spelling (the control compared first).
    """
    root = tmp_path / "proj"
    sha = S.git_project(root, {"test_p.py": BASE_BODY}, {"test_p.py": CURRENT_BODY})

    control, _ = S.compare_via_step(shared_reference_layout, root, sha, "tests/test_p.py")
    control_tests = S.sorted_tests(control)
    assert control["outcome"] == "failed", control
    assert control_tests[NODE]["category"] == "newly_failing", control_tests

    absolute, _ = S.compare_via_step(shared_reference_layout, root, sha,
                                     str(root / "tests" / "test_p.py"))
    tests = S.sorted_tests(absolute)
    assert absolute["outcome"] == "failed", (absolute["outcome"], absolute["reason"])
    assert list(tests) == [NODE], list(tests)
    entry = tests[NODE]
    assert entry["category"] == "newly_failing", entry
    assert entry["base_outcome"] == "passed", entry
    assert entry["current_outcome"] == "failed", entry


@pytest.mark.shared_layout_reader
def test_absolute_path_outside_the_test_root_is_refused_request_invalid(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-1-iii
    # angle: failure
    """An absolute path in a sibling directory has no base counterpart: refused, no test run."""
    root = tmp_path / "proj"
    sha = S.git_project(root, {"test_p.py": BASE_BODY}, {"test_p.py": CURRENT_BODY})
    outside = G.make_project(tmp_path / "elsewhere", {"test_p.py": CURRENT_BODY})

    answer, _ = S.compare_via_step(shared_reference_layout, root, sha,
                                   str(outside / "tests" / "test_p.py"))
    assert answer["outcome"] == "error", (answer["outcome"], answer.get("reason"))
    assert answer["reason"] == "request_invalid", answer["reason"]
    assert answer.get("tests") == [], answer.get("tests")
