"""
MODULE: unit_tests/ac_store/test_acd_600c_1_i.py
GOAL: RED tests for ACD-600c-1-i -- a live child its parent does not list still
    keeps the parent open and is named.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _acd_600c_1_helpers as h  # noqa: E402
from _acd_600c_1_helpers import K1, K2, P, Store  # noqa: E402

_UNLISTED_TEXT = re.compile(r"does not list|not listed")


def _parent_with_one_proven_child(store: Store, covered_by: list[str]) -> None:
    store.record(P, level="L1", work_status="todo", covered_by=covered_by)
    store.record(K1)
    store.cover(K1)
    store.cover(P)


@pytest.mark.parametrize(
    ("child", "extra_listed", "extra_fields"),
    [
        ("BO-9600a-1", ["BO-9600a-1"], {}),
        (K2, [], {}),
        ("BO-9700a-1", [], {"parent": P}),
    ],
    ids=["listed-only", "derived-id-only", "parent-field-only"],
)
def test_each_way_of_being_a_child_keeps_the_parent_unchanged(
    tmp_path: Path, child: str, extra_listed: list[str], extra_fields: dict
) -> None:
    # covers: ACD-600c-1-i
    # angle: discrimination
    store = Store(tmp_path)
    _parent_with_one_proven_child(store, [K1, *extra_listed])
    store.record(child, work_status="todo", **extra_fields)
    before = store.path(P).read_bytes()

    entry = h.not_closed(h.rollup(store))

    assert entry["reason_code"] == "open_child", entry
    assert entry["children"] == [
        {"id": child, "work_status": "todo", "listed": bool(extra_listed)}
    ]
    assert store.path(P).read_bytes() == before


def test_command_names_the_unlisted_open_child(tmp_path: Path) -> None:
    # covers: ACD-600c-1-i
    # angle: reachability
    store = Store(tmp_path / "unlisted")
    _parent_with_one_proven_child(store, [K1])
    store.record(K2, work_status="todo")

    entry = h.not_closed(h.rollup(store))

    assert entry["reason_code"] == "open_child", entry
    assert entry["children"] == [{"id": K2, "work_status": "todo", "listed": False}]
    assert _UNLISTED_TEXT.search(entry["reason"]), entry["reason"]

    control = Store(tmp_path / "listed")
    _parent_with_one_proven_child(control, [K1, K2])
    control.record(K2, work_status="todo")
    listed = h.not_closed(h.rollup(control))
    assert listed["children"] == [{"id": K2, "work_status": "todo", "listed": True}]
    assert not _UNLISTED_TEXT.search(listed["reason"]), listed["reason"]


def test_an_unlisted_done_child_without_proof_keeps_the_parent_open(tmp_path: Path) -> None:
    # covers: ACD-600c-1-i
    # angle: discrimination
    store = Store(tmp_path)
    _parent_with_one_proven_child(store, [K1])
    store.record(K2)
    before = store.path(P).read_bytes()

    entry = h.not_closed(h.rollup(store))

    assert entry["reason_code"] == "child_without_proof", entry
    assert entry["children"] == [{"id": K2, "work_status": "done", "listed": False}]
    assert store.path(P).read_bytes() == before

    store.cover(K2)
    h.closed(h.rollup(store))
    assert store.read(P)["work_status"] == "done"
    assert store.read(P)["covered_by"] == [K1]


def test_test_paths_in_covered_by_are_not_children(tmp_path: Path) -> None:
    # covers: ACD-600c-1-i
    # angle: boundary
    store = Store(tmp_path)
    _parent_with_one_proven_child(
        store, [K1, "tests/test_extra.py", "unit_tests/x/test_other.ts"]
    )
    store.record(K2, work_status="todo")
    before = store.path(P).read_bytes()

    entry = h.not_closed(h.rollup(store))

    assert h.child_ids(entry) == [K2], entry
    assert store.path(P).read_bytes() == before
