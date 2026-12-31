"""
MODULE: unit_tests/ac_store/test_acd_600c_1_ii.py
GOAL: RED tests for ACD-600c-1-ii -- a retired child (superseded or deprecated)
    neither blocks a parent nor finishes it.

The commit-gate tests run check_done_proof.py in precommit, ci-changed and ci
against a throwaway git repo (_acs_900d_4_fixtures).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE.parent / "commit_guardian"))
import _acd_600c_1_helpers as h  # noqa: E402
import _acs_900d_4_fixtures as fx  # noqa: E402
from _acd_600c_1_helpers import K1, K2, P, Store  # noqa: E402

K3 = "BO-9500a-3"
SUCCESSOR = "BO-9600a-1"
PB = "BO-9500b"
PB_KIDS = ["BO-9500b-1", "BO-9500b-2"]


def _retired_family(store: Store) -> None:
    """BO-9500a: one proven, one deprecated todo, one superseded todo child."""
    store.record(P, level="L1", work_status=None, covered_by=[K1, K2, K3])
    store.record(K1)
    store.cover(K1)
    store.record(K2, work_status="todo", status="deprecated")
    store.record(K3, work_status="todo", status="superseded_by", superseded_by=[SUCCESSOR])
    store.record(SUCCESSOR, work_status="todo")


def _only_deprecated(store: Store, *, parent_covered: bool) -> None:
    """BO-9500b: two deprecated children that read done and are covered."""
    store.record(PB, level="L1", work_status="todo", covered_by=PB_KIDS)
    for kid in PB_KIDS:
        store.record(kid, status="deprecated")
        store.cover(kid)
    if parent_covered:
        store.cover(PB)


def test_command_closes_a_parent_with_deprecated_and_superseded_children(tmp_path: Path) -> None:
    # covers: ACD-600c-1-ii
    # angle: reachability
    store = Store(tmp_path)
    _retired_family(store)

    answer = h.rollup(store)

    h.closed(answer)
    assert store.read(P)["work_status"] == "done"


def test_commit_and_ci_rollups_ignore_a_deprecated_child(tmp_path: Path) -> None:
    # covers: ACD-600c-1-ii
    # angle: discrimination
    repo = fx.make_repo(tmp_path / "repo")
    k1, k2, k3 = fx.KIDS
    fx.write_successor(repo)
    fx.write_record(repo, fx.kid_record(k1, "live_done"))
    fx.write_covering_test(repo, k1)
    fx.write_record(
        repo,
        fx.ac_record(k2, status="deprecated", work_status="todo", depends_on=[fx.PARENT_ID]),
    )
    fx.write_record(repo, fx.kid_record(k3, "retired_todo"))
    parent = fx.write_record(
        repo,
        fx.ac_record(fx.PARENT_ID, level="L1", work_status="done", covered_by=list(fx.KIDS)),
    )
    fx.commit_base(repo, exclude=(parent.relative_to(repo),))
    fx.stage(repo, parent)

    verdicts = fx.composite_verdicts(repo, parent)
    results = fx.run_all_done_proof_paths(repo)

    for path_name, proc in results.items():
        assert proc.returncode == 0, f"{path_name} refused the parent: {fx.out(proc)!r}"
        assert not fx.done_proof_refusals(proc), f"{path_name}: {fx.out(proc)!r}"
    assert verdicts["precommit"] == [], verdicts
    assert verdicts["ci"] == [k1], verdicts


def test_a_deprecated_record_is_not_a_child_but_is_not_retired(tmp_path: Path) -> None:
    # covers: ACD-600c-1-ii
    # angle: discrimination
    repo = fx.make_repo(tmp_path / "repo")
    store = Store(repo)
    _retired_family(store)

    h.closed(h.rollup(store))

    sys.path.insert(0, str(h.AC_STORE_SRC))
    import ac_retirement  # noqa: PLC0415

    record = store.read(K2)
    assert ac_retirement.is_retired(record, {P, K1, K2, K3, SUCCESSOR}) is False

    fx.commit_base(repo)
    deprecated_done = store.record(K2, work_status="done", status="deprecated")
    fx.stage(repo, deprecated_done)
    proc = fx.done_proof(repo)
    assert proc.returncode != 0, fx.out(proc)
    assert K2 in fx.done_proof_refusals(proc), fx.out(proc)


@pytest.mark.parametrize(
    "successors", [["ZZ-999"], [], [K2]], ids=["missing", "empty", "itself"]
)
def test_a_superseded_child_without_a_real_successor_still_blocks(
    tmp_path: Path, successors: list[str]
) -> None:
    # covers: ACD-600c-1-ii
    # angle: boundary
    store = Store(tmp_path)
    store.finished(parent_work_status="todo", parent_covered=True)
    store.record(K2, work_status="todo", status="superseded_by", superseded_by=successors)
    before = store.path(P).read_bytes()

    entry = h.not_closed(h.rollup(store))

    assert h.child_ids(entry) == [K2], entry
    assert store.path(P).read_bytes() == before


def test_a_parent_with_only_deprecated_children_is_never_closed(tmp_path: Path) -> None:
    # covers: ACD-600c-1-ii
    # angle: discrimination
    store = Store(tmp_path)
    _only_deprecated(store, parent_covered=True)
    before = store.path(PB).read_bytes()

    entry = h.not_closed(h.rollup(store, PB), PB)

    assert entry["reason_code"] == "no_live_child", entry
    assert store.path(PB).read_bytes() == before


def _gate_over_deprecated_only(root: Path, *, parent_cover: bool) -> dict:
    repo = fx.make_repo(root)
    kids = list(fx.KIDS[:2])
    for kid in kids:
        fx.write_record(
            repo,
            fx.ac_record(kid, status="deprecated", work_status="done", depends_on=[fx.PARENT_ID]),
        )
        fx.write_covering_test(repo, kid)
    if parent_cover:
        fx.write_covering_test(repo, fx.PARENT_ID)
    parent = fx.write_record(
        repo, fx.ac_record(fx.PARENT_ID, level="L1", work_status="done", covered_by=kids)
    )
    fx.commit_base(repo, exclude=(parent.relative_to(repo),))
    fx.stage(repo, parent)
    return fx.run_all_done_proof_paths(repo)


def test_only_deprecated_children_fall_back_to_own_proof_on_both_paths(tmp_path: Path) -> None:
    # covers: ACD-600c-1-ii
    # angle: discrimination
    with_own = _gate_over_deprecated_only(tmp_path / "own", parent_cover=True)
    without_own = _gate_over_deprecated_only(tmp_path / "none", parent_cover=False)

    for path_name, proc in with_own.items():
        assert proc.returncode == 0, f"{path_name} refused with own test: {fx.out(proc)!r}"
    for path_name, proc in without_own.items():
        assert proc.returncode != 0, f"{path_name} accepted without own test: {fx.out(proc)!r}"
        assert fx.PARENT_ID in fx.done_proof_refusals(proc), f"{path_name}: {fx.out(proc)!r}"


def test_a_child_with_only_deprecated_children_proves_its_parent_by_its_own_test(
    tmp_path: Path,
) -> None:
    # covers: ACD-600c-1-ii
    # angle: discrimination
    repo = fx.make_repo(tmp_path / "repo")
    child, beneath = fx.KIDS[0], fx.KIDS[1]
    fx.write_record(repo, fx.ac_record(beneath, status="deprecated", depends_on=[child]))
    fx.write_covering_test(repo, beneath)
    fx.write_record(repo, fx.ac_record(child, depends_on=[fx.PARENT_ID], covered_by=[beneath]))
    fx.write_covering_test(repo, child)
    parent = fx.write_record(repo, fx.ac_record(fx.PARENT_ID, level="L1", covered_by=[child]))
    fx.commit_base(repo, exclude=(parent.relative_to(repo),))
    fx.stage(repo, parent)

    for path_name, proc in fx.run_all_done_proof_paths(repo).items():
        assert proc.returncode == 0, f"{path_name} refused the parent: {fx.out(proc)!r}"


def test_the_reason_is_no_live_child_and_not_open_child(tmp_path: Path) -> None:
    # covers: ACD-600c-1-ii
    # angle: criterion
    store = Store(tmp_path)
    _only_deprecated(store, parent_covered=False)
    store.record(P, level="L1", work_status="todo", covered_by=[K1])
    store.record(K1, work_status="todo")

    entry = h.not_closed(h.rollup(store, PB), PB)

    assert entry["reason_code"] == "no_live_child", entry
    assert entry["children"] == []
    assert h.not_closed(h.rollup(store))["reason_code"] == "open_child"
