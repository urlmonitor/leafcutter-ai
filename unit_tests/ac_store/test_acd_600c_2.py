"""
MODULE: unit_tests/ac_store/test_acd_600c_2.py
GOAL: RED tests for ACD-600c-2 -- the roll-up climbs one parent at a time from the
    finished record and stops at the first parent that cannot be closed.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _acd_600c_2_helpers as h  # noqa: E402
from _acd_600c_2_helpers import FIN, GOAL, LOW, MID, SIB  # noqa: E402

_ORDER_DRIVER = """\
import yaml
import mark_ac_done

ac_root, test_root = Path(sys.argv[2]), Path(sys.argv[3])
calls = []
_real = mark_ac_done.mark_ac_done


def _record(*args, **kwargs):
    mid = next(ac_root.rglob("BO-9500a.yaml")).read_text(encoding="utf-8")
    calls.append({
        "ac_id": args[0] if args else kwargs.get("ac_id"),
        "test_root": str(kwargs.get("test_root")),
        "mid_status": yaml.safe_load(mid)["work_status"],
    })
    return _real(*args, **kwargs)


mark_ac_done.mark_ac_done = _record
from parent_rollup import roll_up

roll_up(["BO-9500a-2"], ac_root=ac_root, test_root=test_root)
print(json.dumps(calls))
"""


def test_each_parent_is_closed_by_its_own_writer_call_lower_parent_first(tmp_path: Path) -> None:
    # covers: ACD-600c-2
    # angle: criterion
    store = h.family(tmp_path)

    calls = h.drive(store, _ORDER_DRIVER, store.ac_root, store.test_root)

    assert [c["ac_id"] for c in calls] == [MID, GOAL], calls
    assert [c["test_root"] for c in calls] == [str(store.test_root)] * 2, calls
    assert calls[1]["mid_status"] == "done", calls
    assert store.read(MID)["work_status"] == "done"
    assert store.read(GOAL)["work_status"] == "done"


def test_the_command_climbs_from_the_finished_record_and_lists_both_parents_in_order(
    tmp_path: Path,
) -> None:
    # covers: ACD-600c-2
    # angle: reachability
    store = h.family(tmp_path)

    answer = h.climb(store, FIN)

    assert answer["error"] is None, answer
    assert h.ids(answer["closed"]) == [MID, GOAL], answer
    assert [e["status"] for e in answer["closed"]] == ["todo", "todo"], answer
    assert [e["path"] for e in answer["closed"]] == [
        f"test-component/{MID}.yaml", f"test-component/{GOAL}.yaml",
    ], answer
    assert FIN in answer["closed"][0]["closes_with"], answer
    assert MID in answer["closed"][1]["closes_with"], answer
    assert answer["would_close"] == [] and answer["not_closed"] == [], answer
    assert store.read(MID)["work_status"] == "done"
    assert store.read(GOAL)["work_status"] == "done"


def test_closing_changes_only_the_work_status_line_of_the_two_parent_files(tmp_path: Path) -> None:
    # covers: ACD-600c-2
    # angle: real_artifact
    store = h.family(tmp_path)
    before = h.files_of(store)

    h.climb(store, FIN)

    after = h.files_of(store)
    assert set(after) == set(before)
    changed = sorted(name for name in before if before[name] != after[name])
    assert changed == [f"test-component/{GOAL}.yaml", f"test-component/{MID}.yaml"]
    for name in changed:
        old, new = before[name].splitlines(), after[name].splitlines()
        assert len(old) == len(new), name
        differing = [(o, n) for o, n in zip(old, new) if o != n]
        assert differing == [(b"work_status: todo", b"work_status: done")], name


def test_only_limits_closing_to_the_named_parent_and_reports_the_other_as_not_requested(
    tmp_path: Path,
) -> None:
    # covers: ACD-600c-2
    # angle: boundary
    store = h.family(tmp_path / "one")
    goal_before = store.path(GOAL).read_bytes()

    answer = h.climb(store, FIN, "--only", MID)

    assert h.ids(answer["closed"]) == [MID], answer
    assert [(e["id"], e["reason_code"]) for e in answer["not_closed"]] == [
        (GOAL, "not_requested")
    ], answer
    assert store.path(GOAL).read_bytes() == goal_before

    fresh = h.family(tmp_path / "none")
    before = h.files_of(fresh)

    answer = h.climb(fresh, FIN, "--only", "")

    assert answer["closed"] == [], answer
    assert [(e["id"], e["reason_code"]) for e in answer["not_closed"]] == [
        (MID, "not_requested")
    ], answer
    assert h.files_of(fresh) == before


def test_an_open_sibling_keeps_the_parent_open_and_is_named(tmp_path: Path) -> None:
    # covers: ACD-600c-2
    # angle: criterion
    store = h.family(tmp_path, low="todo")

    answer = h.climb(store, FIN)

    assert answer["closed"] == [], answer
    assert h.ids(answer["not_closed"]) == [MID], answer
    entry = answer["not_closed"][0]
    assert entry["reason_code"] == "open_child", entry
    assert [(c["id"], c["work_status"]) for c in entry["children"]] == [(LOW, "todo")], entry


def test_the_climb_stops_at_the_parent_that_stays_open(tmp_path: Path) -> None:
    # covers: ACD-600c-2
    # angle: discrimination
    store = h.family(tmp_path, low="todo")
    assert store.read(SIB)["work_status"] == "done"
    before = h.files_of(store)

    answer = h.climb(store, FIN)

    mentioned = (
        h.ids(answer["closed"]) + h.ids(answer["would_close"])
        + answer["already_done"] + h.ids(answer["not_closed"])
    )
    assert mentioned == [MID], answer
    assert h.files_of(store) == before


def _bounded_climb(store: h.base.Store, from_id: str) -> dict:
    argv = [sys.executable, h.base.COMMAND, *h.command_args(store, from_id)]
    proc = subprocess.run(
        [str(a) for a in argv], cwd=str(store.root), capture_output=True, text=True,
        encoding="utf-8", errors="replace", check=False, timeout=90,
    )
    assert proc.returncode == 0, f"exit {proc.returncode}: {proc.stderr!r}"
    return json.loads(proc.stdout)


def test_a_parent_without_a_record_or_not_active_ends_the_climb_and_a_parent_loop_terminates(
    tmp_path: Path,
) -> None:
    # covers: ACD-600c-2
    # angle: failure
    missing = h.project(tmp_path / "missing")
    missing.record(GOAL, level="L0", work_status="todo", covered_by=[MID])
    missing.record(LOW)
    missing.cover(LOW)
    before = h.files_of(missing)

    answer = _bounded_climb(missing, LOW)

    assert h.ids(answer["not_closed"]) == [MID] and answer["closed"] == [], answer
    assert answer["not_closed"][0]["reason"], answer
    assert h.files_of(missing) == before

    inactive = h.family(tmp_path / "inactive")
    inactive.record(
        MID, level="L1", work_status="todo", status="deprecated", covered_by=[LOW, FIN]
    )
    before = h.files_of(inactive)

    answer = _bounded_climb(inactive, FIN)

    assert [(e["id"], e["reason_code"]) for e in answer["not_closed"]] == [
        (MID, "not_active")
    ], answer
    assert answer["closed"] == [], answer
    assert h.files_of(inactive) == before

    loop = h.project(tmp_path / "loop")
    loop.record("BO-9701", level="L0", covered_by=["BO-9702"])
    loop.record("BO-9702", level="L0", covered_by=["BO-9701"])
    before = h.files_of(loop)

    answer = _bounded_climb(loop, "BO-9701")

    assert answer["closed"] == [], answer
    assert answer["not_closed"], answer
    assert all(e["reason"] for e in answer["not_closed"]), answer
    assert h.files_of(loop) == before


def test_a_second_run_changes_no_byte_and_lists_nothing_as_closed(tmp_path: Path) -> None:
    # covers: ACD-600c-2
    # angle: criterion
    store = h.family(tmp_path)
    first = h.climb(store, FIN)
    assert h.ids(first["closed"]) == [MID, GOAL], first
    before = h.files_of(store)

    second = h.climb(store, FIN)

    assert h.files_of(store) == before
    assert second["closed"] == [] and second["would_close"] == [], second
    assert second["already_done"] == [MID, GOAL], second


def test_an_already_done_parent_is_passed_through_and_the_goal_above_it_is_closed(
    tmp_path: Path,
) -> None:
    # covers: ACD-600c-2
    # angle: discrimination
    store = h.family(tmp_path)
    store.record(MID, level="L1", work_status="done", covered_by=[LOW, FIN])
    mid_before = store.path(MID).read_bytes()

    answer = h.climb(store, FIN)

    assert h.ids(answer["closed"]) == [GOAL], answer
    assert answer["already_done"] == [MID], answer
    assert answer["not_closed"] == [], answer
    assert store.path(MID).read_bytes() == mid_before
    assert store.read(GOAL)["work_status"] == "done"


def test_report_only_names_both_parents_counting_the_still_todo_record_as_done(
    tmp_path: Path,
) -> None:
    # covers: ACD-600c-2
    # angle: criterion
    store = h.family(tmp_path, fin="todo")

    answer = h.climb(store, FIN, "--report-only")

    assert h.ids(answer["would_close"]) == [MID, GOAL], answer
    assert FIN in answer["would_close"][0]["closes_with"], answer
    assert MID in answer["would_close"][1]["closes_with"], answer
    assert answer["closed"] == [] and answer["not_closed"] == [], answer


def test_report_only_leaves_every_store_file_byte_identical(tmp_path: Path) -> None:
    # covers: ACD-600c-2
    # angle: discrimination
    store = h.family(tmp_path, fin="todo")
    before = h.files_of(store)

    answer = h.climb(store, FIN, "--report-only")

    assert h.ids(answer["would_close"]) == [MID, GOAL], answer
    assert h.files_of(store) == before
