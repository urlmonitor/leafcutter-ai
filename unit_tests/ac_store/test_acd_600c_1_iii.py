"""
MODULE: unit_tests/ac_store/test_acd_600c_1_iii.py
GOAL: RED tests for ACD-600c-1-iii -- a parent that is built itself stays open
    until it has proof of its own.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _acd_600c_1_helpers as h  # noqa: E402
from _acd_600c_1_helpers import K1, Store  # noqa: E402

KIDS = [f"{K1}-i", f"{K1}-ii"]


def _built_parent(store: Store, *, level: str | None = "L2", **extra: object) -> None:
    """BO-9500a-1, todo, over two done and proven children; no test of its own."""
    store.record(K1, level=level, work_status="todo", covered_by=KIDS, **extra)
    for kid in KIDS:
        store.record(kid, level="L3")
        store.cover(kid)


@pytest.mark.parametrize("agent", [{}, {"assigned_agent": "python-coder"}], ids=["none", "agent"])
@pytest.mark.parametrize("level", ["L2", "L3", None], ids=["L2", "L3", "no-level"])
def test_a_parent_built_itself_without_own_proof_stays_unchanged(
    tmp_path: Path, level: str | None, agent: dict
) -> None:
    # covers: ACD-600c-1-iii
    # angle: discrimination
    store = Store(tmp_path)
    _built_parent(store, level=level, **agent)
    before = store.path(K1).read_bytes()

    entry = h.not_closed(h.rollup(store, K1), K1)

    assert entry["reason_code"] == "no_own_test", entry
    assert store.path(K1).read_bytes() == before


def test_command_answers_no_test_of_its_own(tmp_path: Path) -> None:
    # covers: ACD-600c-1-iii
    # angle: reachability
    store = Store(tmp_path)
    _built_parent(store)

    entry = h.not_closed(h.rollup(store, K1), K1)

    assert entry["reason"] == "no test of its own", entry
    assert entry["reason_code"] == "no_own_test"


def test_a_failing_own_test_is_the_writers_refusal_not_a_missing_test(tmp_path: Path) -> None:
    # covers: ACD-600c-1-iii
    # angle: boundary
    store = Store(tmp_path)
    _built_parent(store)
    store.cover(K1, passing=False)
    before = store.path(K1).read_bytes()

    entry = h.not_closed(h.rollup(store, K1), K1)
    printed = h.writer_refusal_line(store, K1)

    assert entry["reason_code"] == "writer_refused", entry
    assert printed in entry["reason"], (printed, entry["reason"])
    assert store.path(K1).read_bytes() == before


def test_a_passing_own_test_closes_the_built_parent_on_disk(tmp_path: Path) -> None:
    # covers: ACD-600c-1-iii
    # angle: real_artifact
    store = Store(tmp_path)
    _built_parent(store)
    store.cover(K1)

    h.closed(h.rollup(store, K1), K1)

    assert store.read(K1)["work_status"] == "done"


def test_own_proof_or_a_top_level_decides_who_closes(tmp_path: Path) -> None:
    # covers: ACD-600c-1-iii
    # angle: discrimination
    waived = Store(tmp_path / "waived")
    _built_parent(waived, test_required=False, test_rationale="Rolls nothing of its own.")
    h.closed(h.rollup(waived, K1), K1)

    half = Store(tmp_path / "half")
    _built_parent(half, test_required=False)
    assert h.not_closed(h.rollup(half, K1), K1)["reason_code"] == "no_own_test"

    for level, parent, kids in (
        ("L0", "BO-9500", ["BO-9500a", "BO-9500b"]),
        ("L1", "BO-9500a", ["BO-9500a-1", "BO-9500a-2"]),
    ):
        store = Store(tmp_path / level)
        store.record(parent, level=level, work_status="todo", covered_by=kids)
        for kid in kids:
            store.record(kid, level="L1" if level == "L0" else "L2")
            store.cover(kid)
        h.closed(h.rollup(store, parent), parent)
        assert store.read(parent)["work_status"] == "done"
