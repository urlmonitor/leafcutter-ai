"""
MODULE: unit_tests/ac_store/test_acd_600c_1.py
GOAL: RED tests for ACD-600c-1 -- a parent is closed by name only when every live
    child is done and proven; otherwise it stays unchanged with the reason.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _acd_600c_1_helpers as h  # noqa: E402
from _acd_600c_1_helpers import K1, K2, P, Store  # noqa: E402

_JUDGE_DRIVER = """\
import json, sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from parent_rollup import judge_parent

entry = judge_parent(
    sys.argv[4], ac_root=Path(sys.argv[2]), test_root=Path(sys.argv[3]),
    assumed_done=frozenset(sys.argv[5:]),
)
print(json.dumps(entry))
"""


def _judge(store: Store, *assumed_done: str) -> dict:
    driver = store.root / "judge_driver.py"
    driver.write_text(_JUDGE_DRIVER, encoding="utf-8")
    proc = h.run(
        [sys.executable, driver, h.AC_STORE_SRC, store.ac_root, store.test_root, P, *assumed_done],
        store.root,
    )
    assert proc.returncode == 0, f"judge_parent failed: {proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_command_closes_the_finished_parent_and_it_reads_done(tmp_path: Path) -> None:
    # covers: ACD-600c-1
    # angle: reachability
    store = Store(tmp_path)
    store.finished()

    answer = h.rollup(store)

    h.closed(answer)
    assert store.read(P)["work_status"] == "done"


def test_the_writer_is_called_by_name_with_the_parent_id_and_test_root(tmp_path: Path) -> None:
    # covers: ACD-600c-1
    # angle: criterion
    store = Store(tmp_path)
    store.finished()

    _, calls = h.recorded_rollup(store)

    assert [c["ac_id"] for c in calls] == [P], calls
    assert calls[0]["test_root"] is not None
    assert Path(calls[0]["test_root"]).resolve() == store.test_root.resolve()
    assert store.read(P)["work_status"] == "done"


def test_answer_lists_the_closed_parent_and_judge_parent_writes_nothing(tmp_path: Path) -> None:
    # covers: ACD-600c-1
    # angle: boundary
    store = Store(tmp_path / "done")
    store.finished(parent_work_status="todo")
    before = store.snapshot()

    judged = _judge(store)

    assert judged["outcome"] == "would_close", judged
    assert store.snapshot() == before

    pending = Store(tmp_path / "pending")
    pending.finished(parent_work_status="todo")
    pending.record(K2, work_status="todo")
    pending_before = pending.snapshot()
    assert _judge(pending)["outcome"] == "not_closed"
    assert _judge(pending, K2)["outcome"] == "would_close"
    assert pending.snapshot() == pending_before

    answer = h.rollup(store)

    entry = h.closed(answer)
    assert len(answer["closed"]) == 1
    assert entry["path"] == f"{h.GROUP}/{P}.yaml"
    assert entry["status"] == "todo"
    assert sorted(entry["closes_with"]) == [K1, K2]
    assert answer["would_close"] == []
    assert answer["already_done"] == []
    assert answer["error"] is None


@pytest.mark.parametrize("start", [None, "todo", "not_started", "in_progress"])
def test_every_start_value_of_the_parent_is_closed(tmp_path: Path, start: str | None) -> None:
    # covers: ACD-600c-1
    # angle: criterion
    store = Store(tmp_path)
    store.finished(parent_work_status=start)

    answer = h.rollup(store)

    assert h.closed(answer)["status"] == start
    assert store.read(P)["work_status"] == "done"


@pytest.mark.parametrize("open_value", [None, "todo", "not_started", "in_progress"])
def test_an_open_child_means_the_writer_is_never_asked(tmp_path: Path, open_value: str | None) -> None:
    # covers: ACD-600c-1
    # angle: discrimination
    store = Store(tmp_path)
    store.finished(parent_covered=True)
    store.record(K2, work_status=open_value)
    before = store.path(P).read_bytes()

    answer, calls = h.recorded_rollup(store)

    assert h.not_closed(answer)["reason_code"] == "open_child"
    assert calls == []
    assert store.path(P).read_bytes() == before


@pytest.mark.parametrize("open_value", [None, "todo"])
def test_the_open_child_is_named_in_the_answer(tmp_path: Path, open_value: str | None) -> None:
    # covers: ACD-600c-1
    # angle: criterion
    store = Store(tmp_path)
    store.finished(parent_covered=True)
    store.record(K2, work_status=open_value)

    entry = h.not_closed(h.rollup(store))

    assert entry["reason_code"] == "open_child"
    assert entry["children"] == [{"id": K2, "work_status": open_value, "listed": True}]


def _row_not_active(store: Store) -> None:
    store.finished(parent_covered=True)
    store.record(P, level="L1", work_status="todo", status="deprecated", covered_by=[K1, K2])


def _row_no_live_child(store: Store) -> None:
    store.record(P, level="L1", work_status="todo")
    store.cover(P)


def _row_open_child(store: Store) -> None:
    store.finished(parent_work_status="todo", parent_covered=True)
    store.record(K2, work_status="todo")


def _row_child_without_proof(store: Store) -> None:
    store.finished(parent_work_status="todo", parent_covered=True)
    (store.test_root / "test_bo_9500a_2.py").unlink()


def _row_record_unreadable(store: Store) -> None:
    store.finished(parent_work_status="todo", parent_covered=True)
    store.path(K2).write_text("id: [unclosed\n  : :\n", encoding="utf-8")


def _row_writer_refused(store: Store) -> None:
    store.finished(parent_work_status="todo")
    store.cover(P, passing=False)


@pytest.mark.parametrize(
    ("arrange", "reason_code"),
    [
        (_row_not_active, "not_active"),
        (_row_no_live_child, "no_live_child"),
        (_row_open_child, "open_child"),
        (_row_child_without_proof, "child_without_proof"),
        (_row_record_unreadable, "record_unreadable"),
        (_row_writer_refused, "writer_refused"),
    ],
)
def test_the_parent_stays_byte_identical_unless_every_condition_holds(
    tmp_path: Path, arrange, reason_code: str
) -> None:
    # covers: ACD-600c-1
    # angle: discrimination
    store = Store(tmp_path)
    arrange(store)
    before = store.path(P).read_bytes()

    entry = h.not_closed(h.rollup(store))

    assert entry["reason_code"] == reason_code, entry
    assert store.path(P).read_bytes() == before
    if reason_code == "record_unreadable":
        assert f"{K2}.yaml" in json.dumps(entry), entry


def test_a_writer_that_returns_zero_without_done_leaves_the_bytes_as_before(tmp_path: Path) -> None:
    # covers: ACD-600c-1
    # angle: discrimination
    store = Store(tmp_path)
    store.finished(parent_work_status="todo")
    before = store.path(P).read_bytes()

    answer, calls = h.recorded_rollup(store, fake_zero=True)

    h.not_closed(answer)
    assert [c["ac_id"] for c in calls] == [P]
    assert store.path(P).read_bytes() == before


@pytest.mark.parametrize("beneath", [False, True], ids=["direct", "beneath"])
def test_the_child_without_proof_is_named_by_the_direct_child(tmp_path: Path, beneath: bool) -> None:
    # covers: ACD-600c-1
    # angle: discrimination
    store = Store(tmp_path)
    store.finished(parent_covered=True)
    (store.test_root / "test_bo_9500a_2.py").unlink()
    if beneath:
        store.record(K2, covered_by=[f"{K2}-i"])
        store.record(f"{K2}-i", level="L3")
    before = store.path(P).read_bytes()

    entry = h.not_closed(h.rollup(store))

    assert entry["reason_code"] == "child_without_proof", entry
    assert h.child_ids(entry) == [K2]
    assert store.path(P).read_bytes() == before


def test_the_writers_refusal_reason_is_passed_on_as_printed(tmp_path: Path) -> None:
    # covers: ACD-600c-1
    # angle: discrimination
    store = Store(tmp_path)
    store.finished(parent_work_status="todo")
    store.cover(P, passing=False)
    before = store.path(P).read_bytes()

    entry = h.not_closed(h.rollup(store))
    printed = h.writer_refusal_line(store, P)

    assert entry["reason_code"] == "writer_refused", entry
    assert printed in entry["reason"], (printed, entry["reason"])
    assert store.path(P).read_bytes() == before


def test_without_a_judgable_run_nothing_is_closed(tmp_path: Path) -> None:
    # covers: ACD-600c-1
    # angle: boundary
    store = Store(tmp_path)
    store.finished(parent_work_status="todo")
    before = store.snapshot()
    missing = tmp_path / "does-not-exist"

    for ac_root, test_root in ((missing, store.test_root), (store.ac_root, missing)):
        proc = h.run(
            [sys.executable, h.COMMAND, "--ac-root", ac_root, "--test-root", test_root,
             "--parent", P],
            tmp_path,
        )
        assert proc.returncode == 1, f"exit {proc.returncode}: {proc.stderr}"
        answer = json.loads(proc.stdout)
        assert answer["error"] and answer["closed"] == [], answer
        assert store.snapshot() == before

    no_parent = h.run(
        [sys.executable, h.COMMAND, "--ac-root", store.ac_root, "--test-root", store.test_root],
        tmp_path,
    )
    assert no_parent.returncode == 2 and "--parent" in no_parent.stderr, no_parent.stderr

    entry = h.not_closed(h.rollup(store, "BO-9999a"), "BO-9999a")
    assert entry["reason_code"] == "parent_missing", entry
    assert store.snapshot() == before


def test_the_finished_parent_is_written_to_the_store_on_disk(tmp_path: Path) -> None:
    # covers: ACD-600c-1
    # angle: real_artifact
    store = Store(tmp_path)
    store.finished(parent_work_status="todo")
    before = store.path(P).read_bytes().splitlines(keepends=True)

    h.rollup(store)

    after = store.path(P).read_bytes().splitlines(keepends=True)
    assert store.read(P)["work_status"] == "done"
    assert len(after) == len(before)
    changed = [(a, b) for a, b in zip(before, after, strict=True) if a != b]
    assert len(changed) == 1, changed
    assert changed[0][0].startswith(b"work_status: todo")
    assert changed[0][1].startswith(b"work_status: done")


@pytest.mark.shared_layout_reader
def test_the_deployed_command_closes_a_finished_parent(
    shared_reference_layout: Path, tmp_path: Path
) -> None:
    # covers: ACD-600c-1
    # angle: deployed
    deployed = sorted(shared_reference_layout.rglob("close_finished_parents.py"))
    assert deployed, "close_finished_parents.py is not in the deployed layout"
    assert (deployed[0].parent / "parent_rollup.py").is_file(), "parent_rollup.py not deployed"
    store = Store(tmp_path)
    store.finished()

    answer = h.rollup(store, command=deployed[0])

    h.closed(answer)
    assert store.read(P)["work_status"] == "done"
