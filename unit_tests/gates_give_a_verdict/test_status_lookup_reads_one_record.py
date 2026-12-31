"""
MODULE: unit_tests/gates_give_a_verdict/test_status_lookup_reads_one_record.py
GOAL: RED tests: after a failing test, the AC enforcement plugin looks up one AC's
    work_status without reading the whole store.
BUSINESS CONTEXT: The first real build-feature run got "no red outcome" for correct
    tests: the plugin parsed every record after the first failure, which took longer
    than the gate's time limit. The count of files read is pinned, never the time.
"""

from __future__ import annotations

from pathlib import Path

from unit_tests.gates_give_a_verdict import _store_support as s


def _store(root: Path) -> Path:
    """Forty records in four folders, as a stand-in for the thousands of the real store."""
    store = root / "store"
    for n in range(40):
        s.write_record(store, f"area{n % 4}/TST-{n}.yaml", f"TST-{n}", "done" if n % 2 else "todo")
    return store


def test_a_failing_test_reads_only_its_own_record(tmp_path: Path):
    # covers: DK-900b-1
    # covers: TQ-100b-1
    # angle: criterion
    run = s.run_plugin(tmp_path, _store(tmp_path), [s.failing_test("test_not_done", "TST-6")])
    assert run.outcomes == {"test_not_done": "xfail"}, run.output
    assert run.opened == ["area2/TST-6.yaml"], f"{len(run.opened)} store files were read for one lookup"


def test_several_failing_tests_read_only_the_records_they_cover(tmp_path: Path):
    # covers: DK-900b-1
    # covers: TQ-100b-2
    # angle: boundary
    tests = [
        s.failing_test("test_first", "TST-3"),
        s.failing_test("test_second_same_record", "TST-3"),
        s.failing_test("test_third", "TST-8"),
    ]
    run = s.run_plugin(tmp_path, _store(tmp_path), tests)
    assert run.outcomes == {"test_first": "failed", "test_second_same_record": "failed", "test_third": "xfail"}
    assert run.opened == ["area0/TST-8.yaml", "area3/TST-3.yaml"], f"{len(run.opened)} store files were read"


def test_the_done_record_check_of_a_self_downgraded_test_reads_only_its_record(tmp_path: Path):
    # covers: DK-900b-1
    # covers: TQ-100c-2
    # angle: boundary
    tests = [s.failing_test("test_marked", "TST-5", marker="xfail")]
    run = s.run_plugin(tmp_path, _store(tmp_path), tests)
    assert run.outcomes == {"test_marked": "failed"}, run.output
    assert run.opened == ["area1/TST-5.yaml"], f"{len(run.opened)} store files were read for one lookup"
