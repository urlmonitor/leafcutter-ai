"""TQ-700a-3: every test asked for by name gets its own result, including one that was not found.

Each test runs the DEPLOYED shared step (shared reference layout, no build.py of its own) as a
subprocess on a real workspace: tests/test_fx.py::test_one passes, tests/test_fx.py::test_gone is
defined by no file.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700a3_support as A  # noqa: E402


@pytest.mark.shared_layout_reader
def test_request_for_two_nodeids_answers_exactly_two_requested_entries(shared_reference_layout, tmp_path):
    # covers: TQ-700a-3
    # angle: criterion
    """Exactly two per-test entries, one per requested id, none merged or dropped."""
    answer = A.answer_of(Path(shared_reference_layout), A.present_and_missing_request(tmp_path))
    ids = [t["nodeid"] for t in answer["tests"]]
    assert sorted(ids) == sorted([A.ONE, A.GONE]), answer["tests"]
    assert len(ids) == 2, answer["tests"]


@pytest.mark.shared_layout_reader
def test_missing_requested_test_entry_is_not_run_not_collected(shared_reference_layout, tmp_path):
    # covers: TQ-700a-3
    # angle: failure
    """test_gone: outcome not-run, kind not-run, reason not_collected."""
    answer = A.answer_of(Path(shared_reference_layout), A.present_and_missing_request(tmp_path))
    entry = A.only_entry(answer, A.GONE)
    assert entry["outcome"] == "not-run", entry
    assert entry["kind"] == "not-run", entry
    assert entry.get("reason") == "not_collected", entry


@pytest.mark.shared_layout_reader
def test_missing_requested_test_makes_the_run_error_never_passed(shared_reference_layout, tmp_path):
    # covers: TQ-700a-3
    # angle: discrimination
    """The run is error / requested_test_not_collected although test_one passed.

    Wrong versions caught: the run outcome derived only from collected tests (passed); the
    requested_test_not_collected condition dropped (a different reason or a plain failed).
    """
    answer = A.answer_of(Path(shared_reference_layout), A.present_and_missing_request(tmp_path))
    assert A.only_entry(answer, A.ONE)["outcome"] == "passed", answer["tests"]
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "requested_test_not_collected", answer
    assert answer["outcome"] != "passed"


@pytest.mark.shared_layout_reader
def test_present_requested_test_keeps_its_real_passed_outcome(shared_reference_layout, tmp_path):
    # covers: TQ-700a-3
    # angle: criterion
    """test_one is passed from the real run, with no reason; test_gone's reason is not leaked onto it."""
    answer = A.answer_of(Path(shared_reference_layout), A.present_and_missing_request(tmp_path))
    entry = A.only_entry(answer, A.ONE)
    assert entry["outcome"] == "passed", entry
    assert entry.get("reason") != "not_collected", entry
    assert entry["kind"] != "not-run", entry


@pytest.mark.shared_layout_reader
def test_directory_named_whole_beside_a_nodeid_inside_it_keeps_every_test(
        shared_reference_layout, tmp_path):
    # covers: TQ-700a-3
    # angle: boundary
    """Asking for tests/ and for tests/test_fx.py::test_one runs every test of tests/.

    Naming one test inside a directory that is also asked for whole must not narrow that file to
    the one test: test_two, asked for through the directory, still gets its own passed result.
    """
    args = A.directory_and_nodeid_request(tmp_path)
    answer = A.answer_of(Path(shared_reference_layout), args)
    outcomes = {t["nodeid"]: t["outcome"] for t in answer["tests"]}
    assert outcomes == {A.ONE: "passed", A.TWO: "passed"}, answer["tests"]
    assert answer["outcome"] == "passed", answer
