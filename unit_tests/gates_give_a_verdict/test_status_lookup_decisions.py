"""
MODULE: unit_tests/gates_give_a_verdict/test_status_lookup_decisions.py
GOAL: Guard rail for the faster status lookup: for every shape a store can have, each
    failing test gets the same decision as a read of the whole store gives.
BUSINESS CONTEXT: These pass on today's code on purpose. A lookup that reads only
    ``<id>.yaml`` must fall back to the whole store when that is not exactly one file
    holding the id; each row below breaks one shortcut.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from unit_tests.gates_give_a_verdict import _store_support as s


def _odd_store(root: Path) -> Path:
    store = root / "store"
    for ac_id, status in (("AA-1", "todo"), ("AA-2", "in_progress"), ("AA-3", "done"), ("AA-4", "(none)"),
                          ("AA-5", None), ("AA-6", "blocked")):
        s.write_record(store, f"plain/{ac_id}.yaml", ac_id, status)
    # two files with one id: the last path in sorted order wins
    s.write_record(store, "a/AA-8.yaml", "AA-8", "done")
    s.write_record(store, "b/AA-8.yaml", "AA-8", "todo")
    s.write_record(store, "a/AA-9.yaml", "AA-9", "todo")
    s.write_record(store, "b/AA-9.yaml", "AA-9", "done")
    # the file name and the id differ
    s.write_record(store, "c/AA-10.yaml", "ZZ-10", "todo")
    s.write_record(store, "c/other-name.yaml", "AA-10", "todo")
    s.write_record(store, "c/AA-11.yaml", "ZZ-11", "todo")
    s.write_record(store, "c/legacy-name.yaml", "AA-12", "todo")
    # records that cannot be used
    s.write_raw(store, "d/AA-13.yaml", "id: AA-13\nwork_status: [unclosed\n")
    s.write_raw(store, "d/AA-14.yaml", ": : not yaml {\n")
    s.write_record(store, "d/copy-of-14.yaml", "AA-14", "todo")
    s.write_raw(store, "d/AA-15.yaml", "- id: AA-15\n- work_status: todo\n")
    (store / "d" / "AA-16.yaml").mkdir()  # cannot be opened as a file, on any platform
    return store


#: AC id -> the decision without strict mode
EXPECTED = {
    "AA-1": "xfail", "AA-2": "xfail", "AA-3": "failed", "AA-4": "failed", "AA-5": "failed", "AA-6": "xfail",
    "AA-7": "failed",  # no record at all
    "AA-8": "xfail", "AA-9": "failed",
    "AA-10": "xfail", "ZZ-10": "xfail", "AA-11": "failed", "AA-12": "xfail",
    "AA-13": "failed", "AA-14": "xfail", "AA-15": "failed", "AA-16": "failed",
}
DANGLING = {"AA-7", "AA-11", "AA-13", "AA-15", "AA-16"}


def _name(ac_id: str) -> str:
    return "test_" + ac_id.replace("-", "_").lower()


@pytest.mark.parametrize("strict", ["", "1"], ids=["strict-off", "strict-on"])
def test_every_store_shape_keeps_its_decision(tmp_path: Path, strict: str):
    # covers: TQ-100b-1
    # covers: TQ-100b-1-ii
    # covers: TQ-100b-2
    # angle: discrimination
    tests = [s.failing_test(_name(ac_id), ac_id) for ac_id in EXPECTED]
    # a done record never lets its test downgrade itself; a not-done one keeps its own skip
    tests += [s.failing_test("test_done_with_xfail_marker", "AA-3", marker="xfail"),
              s.failing_test("test_todo_with_skip_marker", "AA-1", marker="skip")]
    run = s.run_plugin(tmp_path, _odd_store(tmp_path), tests, strict=strict)
    expected = {_name(a): ("failed" if strict else d) for a, d in EXPECTED.items()}
    expected |= {"test_done_with_xfail_marker": "failed", "test_todo_with_skip_marker": "skipped"}
    assert run.outcomes == expected, run.output
    reported = {line.split(" covers ")[1].split(",")[0]
                for line in run.output.splitlines() if "absent from the AC store" in line}
    assert reported == DANGLING, run.output
