"""TQ-700e-3-i: a test whose body passed but whose teardown broke is an error, not a pass.

Each test executes the DEPLOYED test-run step from the shared reference layout on a project whose
``test_td`` body passes while its fixture teardown raises OSError "cleanup failed".
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700e3_support as T  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_teardown_failure_appears_once_as_error_with_verbatim_oserror(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-3-i
    # angle: failure
    """test_td has exactly one entry, outcome error, with the verbatim OSError: cleanup failed."""
    answer, _ = T.answer_of(shared_reference_layout, T.teardown_request(tmp_path))
    found = T.entries(answer, "::test_td")
    assert len(found) == 1, answer
    assert found[0]["outcome"] == "error", found[0]
    assert "OSError: cleanup failed" in (found[0]["message"] or ""), found[0]


@pytest.mark.shared_layout_reader
def test_teardown_failure_test_is_not_also_listed_as_passed(shared_reference_layout, tmp_path):
    # covers: TQ-700e-3-i
    # angle: discrimination
    """The passed set and the passed count exclude test_td.

    Wrong versions caught: the call-phase pass is kept beside the teardown error; the teardown
    phase condition is dropped so only the call report counts.
    """
    answer, _ = T.answer_of(shared_reference_layout, T.teardown_request(tmp_path))
    assert answer["tests"], answer
    passed = [t["nodeid"] for t in answer["tests"] if t["outcome"] == "passed"]
    assert passed == [], answer
    assert not [t for t in T.entries(answer, "::test_td") if t["outcome"] == "passed"], answer
    assert [t["outcome"] for t in answer["tests"]] == ["error"], answer
    # control row: with a healthy teardown the same test IS passed, so the exclusion is earned
    healthy = S.make_project(tmp_path / "h", {"test_td.py": "def test_td():\n    assert True\n"},
                             ini=T.CONTINUE_INI)
    ok, _ = T.answer_of(shared_reference_layout, S.path_request(healthy, "tests/test_td.py"))
    assert [t["outcome"] for t in ok["tests"]] == ["passed"], ok


@pytest.mark.shared_layout_reader
def test_run_with_a_teardown_error_is_error(shared_reference_layout, tmp_path):
    # covers: TQ-700e-3-i
    # angle: criterion
    """The run outcome is error and the exit status is the error status."""
    answer, status = T.answer_of(shared_reference_layout, T.teardown_request(tmp_path))
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "test_error", answer
    assert status == S.EXIT_STATUS["error"], status


@pytest.mark.shared_layout_reader
def test_step_cli_reports_a_teardown_error_once(shared_reference_layout, tmp_path):
    # covers: TQ-700e-3-i
    # angle: reachability
    """Run the deployed run_tests.py as a subprocess; stdout holds one error entry for test_td."""
    proc = S.run_step(shared_reference_layout, T.teardown_request(tmp_path))
    answer = S.one_object(proc)
    found = T.entries(answer, "::test_td")
    assert len(found) == 1, answer
    assert found[0]["outcome"] == "error", found[0]
    assert "OSError: cleanup failed" in (found[0]["message"] or ""), found[0]
    assert answer["outcome"] == "error", answer
    assert proc.returncode == S.EXIT_STATUS["error"] != 0
