"""TQ-700c-3: each test states which requirements it covers and whether each is finished."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700c3_support as C  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_covers_lists_each_ac_with_work_status_read_from_the_store_at_run_time(
        shared_reference_layout, tmp_path):
    # covers: TQ-700c-3
    # angle: criterion
    """AC-1: covers lists FX-100a-1 todo and FX-100a-2 done; a changed store changes the next answer."""
    root = S.make_project(tmp_path / "proj", {"test_both.py": C.both_and_plain_source()})
    store = C.write_store(tmp_path, {C.TODO_ID: "todo", C.DONE_ID: "done"})
    _, first = C.run(shared_reference_layout, root, store, "tests/test_both.py")
    both = C.by_function(first)["test_both"]
    assert C.covers_map(both) == {C.TODO_ID: "todo", C.DONE_ID: "done"}, both["covers"]
    assert len(both["covers"]) == 2, both["covers"]

    store = C.write_store(tmp_path, {C.TODO_ID: "in_progress", C.DONE_ID: "todo"})
    _, second = C.run(shared_reference_layout, root, store, "tests/test_both.py")
    both = C.by_function(second)["test_both"]
    assert C.covers_map(both) == {C.TODO_ID: "in_progress", C.DONE_ID: "todo"}, both["covers"]


@pytest.mark.shared_layout_reader
def test_untagged_test_has_an_empty_covers_list(shared_reference_layout, tmp_path):
    # covers: TQ-700c-3
    # angle: boundary
    """AC-2: test_plain carries covers == [] (not null, not absent) next to a tagged test."""
    root = S.make_project(tmp_path / "proj", {"test_both.py": C.both_and_plain_source()})
    store = C.write_store(tmp_path, {C.TODO_ID: "todo", C.DONE_ID: "done"})
    _, answer = C.run(shared_reference_layout, root, store, "tests/test_both.py")
    tests = C.by_function(answer)
    # control: the tagged sibling carries the new item shape, so an empty list is not the old shape
    assert C.covers_map(tests["test_both"]) == {C.TODO_ID: "todo", C.DONE_ID: "done"}
    plain = tests["test_plain"]
    assert "covers" in plain, plain
    assert plain["covers"] == [], plain
    assert plain["outcome"] == "passed", plain


@pytest.mark.shared_layout_reader
@pytest.mark.parametrize("status", ["todo", "done", "active"])
def test_failed_outcome_does_not_depend_on_the_covered_acs_work_status(
        shared_reference_layout, tmp_path, status):
    # covers: TQ-700c-3
    # angle: discrimination
    """AC-3: test_both is failed whether its covered ACs are todo, done or active; plain stays passed.

    Catches: dropping the work_status independence (a done exemption) and downgrading a test that
    covers a not-done AC to xfailed.
    """
    root = S.make_project(tmp_path / "proj", {"test_both.py": C.both_and_plain_source()})
    store = C.write_store(tmp_path, {C.TODO_ID: status, C.DONE_ID: status})
    proc, answer = C.run(shared_reference_layout, root, store, "tests/test_both.py")
    tests = C.by_function(answer)
    assert tests["test_both"]["outcome"] == "failed", tests["test_both"]
    assert C.covers_map(tests["test_both"]) == {C.TODO_ID: status, C.DONE_ID: status}
    assert tests["test_plain"]["outcome"] == "passed", tests["test_plain"]
    assert answer["counts"]["failed"] == 1, answer["counts"]
    assert answer["counts"].get("xfailed", 0) == 0, answer["counts"]
    assert answer["outcome"] == "failed", answer
    assert proc.returncode == S.EXIT_STATUS["failed"], proc.stderr
