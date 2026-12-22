"""TQ-700g-1: every run prints exactly one complete answer and exits by its outcome.

The step (``scripts/ac_store/run_tests.py``) does not exist yet. Each test drives the DEPLOYED
copy from the shared reference layout as a subprocess (see ``_tq700g1_support`` for the command
line the step must accept). Exit statuses are 0 passed, 1 failed, 2 error, 3 incomplete.
"""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402

KINDS = ("passed", "failed", "error", "incomplete")


def _run_kind(layout: Path, kind: str, tmp_path: Path):
    args, expected = S.request_for(kind, tmp_path / kind)
    proc = S.run_step(layout, args)
    return proc, expected


@pytest.mark.shared_layout_reader
def test_standard_output_of_each_run_is_exactly_one_json_object(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-1
    # angle: criterion
    """Passed, failed, error and incomplete runs each print one json.loads-parsable object."""
    for kind in KINDS:
        proc, expected = _run_kind(shared_reference_layout, kind, tmp_path)
        answer = S.one_object(proc)
        assert answer["outcome"] == expected, (kind, answer)
        assert proc.stdout.strip().startswith("{") and proc.stdout.strip().endswith("}")


@pytest.mark.shared_layout_reader
def test_object_holds_every_run_field_and_one_entry_per_reported_test(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-1
    # angle: boundary
    """Every named run field is present in every answer; interpreter carries path and version."""
    for kind in KINDS:
        proc, _ = _run_kind(shared_reference_layout, kind, tmp_path)
        answer = S.one_object(proc)
        missing = [f for f in S.RUN_FIELDS if f not in answer]
        assert not missing, (kind, missing)
        assert isinstance(answer["interpreter"], dict), answer["interpreter"]
        assert answer["interpreter"].get("path") and answer["interpreter"].get("version")
        assert isinstance(answer["warnings"], list)
        assert isinstance(answer["tests"], list)
    two = S.make_project(tmp_path / "two", {"test_a.py": S.PASSING, "test_b.py": S.FAILING})
    answer = S.one_object(S.run_step(shared_reference_layout, ["--test-root", str(two)]))
    nodeids = sorted(t["nodeid"] for t in answer["tests"])
    assert nodeids == ["tests/test_a.py::test_ok", "tests/test_b.py::test_bad"], nodeids
    assert answer["collected"] == 2


@pytest.mark.shared_layout_reader
def test_exit_code_is_null_when_no_test_session_was_started(shared_reference_layout, tmp_path):
    # covers: TQ-700g-1
    # angle: boundary
    """An invalid request and an unreadable AC store give exit_code null; real runs do not.

    A refused layout is the third no-session case; its request form belongs to TQ-700b and
    is not available to this record.
    """
    layout = shared_reference_layout
    invalid = S.one_object(S.run_step(layout, ["--frobnicate"]))
    assert invalid["exit_code"] is None, invalid
    unreadable = S.one_object(S.run_step(layout, [
        "--test-root", str(tmp_path), "--ac-root", str(tmp_path / "no-such-store"),
        "--ac-ids", "ZZ-1-1"]))
    assert unreadable["exit_code"] is None, unreadable
    # control rows: a started session carries pytest's own integer exit code
    passed = S.one_object(S.run_step(layout, S.request_for("passed", tmp_path / "p")[0]))
    failed = S.one_object(S.run_step(layout, S.request_for("failed", tmp_path / "f")[0]))
    assert passed["exit_code"] == 0, passed
    assert failed["exit_code"] == 1, failed


@pytest.mark.shared_layout_reader
def test_run_id_differs_between_any_two_runs(shared_reference_layout, tmp_path):
    # covers: TQ-700g-1
    # angle: boundary
    """Identical requests, started back to back and concurrently, never share a run_id."""
    layout = shared_reference_layout
    args, _ = S.request_for("passed", tmp_path / "p")
    sequential = [S.one_object(S.run_step(layout, args))["run_id"] for _ in range(2)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        concurrent = list(pool.map(
            lambda _: S.one_object(S.run_step(layout, args))["run_id"], range(3)))
    ids = sequential + concurrent
    assert all(isinstance(i, str) and i for i in ids), ids
    assert len(set(ids)) == len(ids), ids


@pytest.mark.shared_layout_reader
def test_process_exit_status_is_zero_for_passed_and_distinct_non_zero_for_the_other_three(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-1
    # angle: discrimination
    """Real runs give 0, 1, 2 and 3. Caught: failed, error and incomplete sharing one status."""
    statuses = {}
    for kind in KINDS:
        proc, _ = _run_kind(shared_reference_layout, kind, tmp_path)
        S.one_object(proc)
        statuses[kind] = proc.returncode
    assert statuses["passed"] == 0, statuses
    non_zero = [statuses[k] for k in ("failed", "error", "incomplete")]
    assert all(s != 0 for s in non_zero), statuses
    assert len(set(non_zero)) == 3, statuses
    assert statuses == S.EXIT_STATUS, statuses
