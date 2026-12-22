"""TQ-700e-3: a file that will not load and a test that breaks in setup are errors; the run cannot pass.

Each integration test executes the DEPLOYED test-run step from the shared reference layout on a
project whose settings continue past collection errors: tests/test_a.py imports a missing module,
tests/test_b.py holds test_ok (passes) and test_setup (its fixture raises RuntimeError "db down").
"""

from __future__ import annotations

import itertools
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700e3_support as T  # noqa: E402
import _tq700g1_support as S  # noqa: E402

sys.path.insert(0, str(S.REPO_ROOT / "scripts" / "ac_store"))

import _rt_outcomes as O  # noqa: E402


@pytest.mark.shared_layout_reader
def test_unloadable_file_is_one_file_level_collection_error_entry(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-3
    # angle: failure
    """tests/test_a.py is one file-level entry: nodeid is the path, function and case_id null."""
    answer, _ = T.answer_of(shared_reference_layout, T.error_request(tmp_path))
    file_entries = [t for t in answer["tests"] if t["nodeid"] == "tests/test_a.py"]
    assert len(file_entries) == 1, answer
    entry = file_entries[0]
    assert entry["function"] is None and entry["case_id"] is None, entry
    assert entry["outcome"] == "error", entry
    assert entry["reason"] == "collection_error", entry
    assert "ModuleNotFoundError: No module named 'tq700e3_module_that_does_not_exist'" in (
        entry["message"] or ""), entry
    # exactly one entry names the broken file: no per-test ids are invented for it
    assert len([t for t in answer["tests"] if t["file"] == "tests/test_a.py"]) == 1, answer


@pytest.mark.shared_layout_reader
def test_setup_failure_is_error_not_run_with_verbatim_runtime_error(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-3
    # angle: failure
    """test_setup: outcome error, kind not-run (its body never ran), message RuntimeError: db down."""
    answer, _ = T.answer_of(shared_reference_layout, T.error_request(tmp_path))
    entry = T.one_entry(answer, "tests/test_b.py::test_setup")
    assert entry["outcome"] == "error", entry
    assert entry["kind"] == "not-run", entry
    assert "RuntimeError: db down" in (entry["message"] or ""), entry


@pytest.mark.shared_layout_reader
def test_healthy_test_beside_the_errors_is_passed(shared_reference_layout, tmp_path):
    # covers: TQ-700e-3
    # angle: criterion
    """test_ok keeps outcome passed in the same run, and is not marked not-run."""
    answer, _ = T.answer_of(shared_reference_layout, T.error_request(tmp_path))
    entry = T.one_entry(answer, "tests/test_b.py::test_ok")
    assert entry["outcome"] == "passed", entry
    # a passed test carries no kind (TQ-700e-4), and in particular is not marked not-run
    assert entry.get("kind") is None, entry
    assert entry["message"] is None, entry


@pytest.mark.shared_layout_reader
def test_run_with_errors_and_a_pass_is_error_never_passed_or_failed(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-3
    # angle: discrimination
    """The run outcome is error and the exit status is the error status.

    Wrong versions caught: the fix reverted; an error line dropped so the erroring tests count as
    cleared and the run reads passed; errors read as ordinary failures (outcome failed).
    """
    answer, status = T.answer_of(shared_reference_layout, T.error_request(tmp_path))
    assert answer["outcome"] == "error", answer
    assert answer["outcome"] not in ("passed", "failed"), answer
    assert answer["reason"] in ("collection_error", "test_error"), answer
    assert status == S.EXIT_STATUS["error"], status
    assert [t["outcome"] for t in answer["tests"]].count("error") == 2, answer
    # the setup error is a test that never ran, not an ordinary assertion failure
    assert T.one_entry(answer, "tests/test_b.py::test_setup")["kind"] == "not-run", answer
    # a run cut short after the setup error keeps that error: it is not dropped on the stream path
    T.assert_setup_error_kept_when_cut_short(shared_reference_layout, tmp_path)
    # control row: the same step on a clean file passes, so the error is not a constant
    clean = S.make_project(tmp_path / "clean", {"test_ok.py": S.PASSING}, ini=T.CONTINUE_INI)
    ok, _ = T.answer_of(shared_reference_layout, S.path_request(clean, "tests/test_ok.py"))
    assert ok["outcome"] == "passed", ok


def test_mixed_outcomes_follow_incomplete_then_error_then_failed_then_passed():
    # covers: TQ-700e-3
    # angle: boundary
    """Each pair of mixed outcomes resolves to the earlier one of incomplete, error, failed, passed."""
    # what each rung contributes to a run: a cut-short session, a per-test error, a failure, a pass
    rung = {
        "incomplete": dict(outcomes=[], completed=False, exit_code=None),
        "error": dict(outcomes=["error"], completed=True, exit_code=1),
        "failed": dict(outcomes=["failed"], completed=True, exit_code=1),
        "passed": dict(outcomes=["passed"], completed=True, exit_code=0),
    }
    order = ["incomplete", "error", "failed", "passed"]
    for earlier, later in itertools.combinations(order, 2):
        outcomes = rung[earlier]["outcomes"] + rung[later]["outcomes"]
        outcome, _ = O.compute_run_outcome(
            outcomes, completed=rung[earlier]["completed"] and rung[later]["completed"],
            exit_code=rung[earlier]["exit_code"], collected=2)
        assert outcome == earlier, (earlier, later, outcome)
    # a cut-short run that also holds an error and a failure is still incomplete
    outcome, _ = O.compute_run_outcome(["error", "failed", "passed"], completed=False,
                                       exit_code=None, collected=3)
    assert outcome == "incomplete"
    # a file that failed to collect beside failures is an error, never failed
    outcome, reason = O.compute_run_outcome(
        ["failed", "passed"], completed=True, exit_code=1, collected=2, collection_error=True)
    assert (outcome, reason) == ("error", "collection_error")
    # control: only passes is passed
    assert O.compute_run_outcome(["passed"], completed=True, exit_code=0, collected=1) == (
        "passed", None)


@pytest.mark.shared_layout_reader
def test_regression_catalog_defect_1_error_lines_dropped_so_an_erroring_test_counts_as_cleared(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-3
    # angle: discrimination
    """Catalog section 3 defect 1: executes the step; neither error is dropped, run cannot pass.

    Wrong versions caught: the fix reverted (ERROR lines dropped, only FAILED read); the collection
    error dropped because the file has no test ids; the setup error read as a passed test.
    """
    answer, status = T.answer_of(shared_reference_layout, T.error_request(tmp_path))
    by_id = {t["nodeid"]: t for t in answer["tests"]}
    assert set(by_id) == {"tests/test_a.py", "tests/test_b.py::test_ok",
                          "tests/test_b.py::test_setup"}, answer
    assert by_id["tests/test_a.py"]["outcome"] == "error", answer
    assert by_id["tests/test_a.py"].get("reason") == "collection_error", answer
    assert by_id["tests/test_b.py::test_setup"]["outcome"] == "error", answer
    assert by_id["tests/test_b.py::test_setup"]["kind"] == "not-run", answer
    assert answer["outcome"] != "passed" and status != 0, (answer, status)
    # the same error line must survive a run that is cut short and rebuilt from its stream
    T.assert_setup_error_kept_when_cut_short(shared_reference_layout, tmp_path)
    # control row: with the two errors removed the same step passes
    clean = S.make_project(tmp_path / "ctl", {"test_ok.py": S.PASSING}, ini=T.CONTINUE_INI)
    ok, ok_status = T.answer_of(shared_reference_layout, S.path_request(clean, "tests/test_ok.py"))
    assert (ok["outcome"], ok_status) == ("passed", 0), ok
