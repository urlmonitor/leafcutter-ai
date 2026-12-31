"""
MODULE: unit_tests/ac_store/test_acd_600c_5.py
GOAL: RED tests for ACD-600c-5 -- one command names every closable parent in the
    store, states how many open parents it judged and changes nothing.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _acd_600c_5_helpers as f  # noqa: E402

h = f.h

UPPER = "BO-9500"
CLOSABLE = "BO-9500a"
LEAVES = ["BO-9500a-1", "BO-9500a-2"]
BLOCKED = "BO-9600a"
RETIRED = "BO-9700a"


def _store(root: Path):
    """Two closable levels, one blocked parent and one deprecated parent; tests log runs."""
    store = h.project(root / "proj")
    log = root / "executed.log"
    log.write_text("", encoding="utf-8")
    store.record(UPPER, level="L0", work_status="todo", covered_by=[CLOSABLE])
    store.record(CLOSABLE, level="L1", work_status="todo", covered_by=LEAVES)
    store.record(BLOCKED, level="L1", work_status="todo", covered_by=[BLOCKED + "-1"])
    store.record(BLOCKED + "-1", work_status="todo")
    store.record(
        RETIRED, level="L1", work_status="todo", status="deprecated", covered_by=[RETIRED + "-1"]
    )
    store.record(RETIRED + "-1")
    for leaf in [*LEAVES, RETIRED + "-1"]:
        store.record(leaf)
        (store.test_root / f"test_{leaf.lower().replace('-', '_')}.py").write_text(
            h._logged(leaf, log), encoding="utf-8"
        )
    return store, log


def _assert_names_both(out: str) -> None:
    assert f.named_ids(out) == {CLOSABLE, UPPER}, out
    for ac_id in (CLOSABLE, UPPER):
        assert any(f"test-component/{ac_id}.yaml" in ln for ln in f.lines_of(out, ac_id)), out


def test_cli_names_the_closable_parent_and_the_one_that_follows_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # covers: ACD-600c-5
    # angle: reachability
    store, log = _store(tmp_path)
    argv = f.args_for(store.ac_root, store.test_root)

    proc = f.run_command(store.root, argv)

    out = f.slashes(proc.stdout)
    assert proc.returncode == 0, f"{proc.stdout!r} {proc.stderr!r}"
    _assert_names_both(out)
    assert any(CLOSABLE in f.named_ids(ln) for ln in f.lines_of(out, UPPER)), out
    assert all(UPPER not in f.named_ids(ln) for ln in f.lines_of(out, CLOSABLE)
               if CLOSABLE + ".yaml" in ln and UPPER + ".yaml" not in ln), out
    assert Counter(h.executed(log)) == Counter(LEAVES), h.executed(log)

    log.write_text("", encoding="utf-8")
    code, out, err = f.run_main(store.root, argv, monkeypatch, capsys)

    assert code == 0, err
    _assert_names_both(f.slashes(out))
    assert Counter(h.executed(log)) == Counter(LEAVES), h.executed(log)


def test_it_states_the_number_of_open_parents_judged(tmp_path: Path) -> None:
    # covers: ACD-600c-5
    # angle: criterion
    store, _log = _store(tmp_path)
    store.record("BO-9800a", level="L1", work_status="done", covered_by=["BO-9800a-1"])
    store.record("BO-9800a-1")

    proc = f.run_command(store.root, f.args_for(store.ac_root, store.test_root))

    assert proc.returncode == 0, f"{proc.stdout!r} {proc.stderr!r}"
    assert f.judged_counts(proc.stdout) == [3], proc.stdout


def test_findings_still_exit_zero(tmp_path: Path) -> None:
    # covers: ACD-600c-5
    # angle: criterion
    store, _log = _store(tmp_path)

    proc = f.run_command(store.root, f.args_for(store.ac_root, store.test_root))

    assert proc.returncode == 0, f"exit {proc.returncode}: {proc.stdout!r} {proc.stderr!r}"
    assert {CLOSABLE, UPPER} <= f.named_ids(proc.stdout), proc.stdout


def test_no_file_in_the_store_changes(tmp_path: Path) -> None:
    # covers: ACD-600c-5
    # angle: criterion
    store, _log = _store(tmp_path)
    before = h.files_of(store)

    proc = f.run_command(store.root, f.args_for(store.ac_root, store.test_root))

    assert {CLOSABLE, UPPER} <= f.named_ids(proc.stdout), f"{proc.stdout!r} {proc.stderr!r}"
    assert h.files_of(store) == before


def test_no_closable_parent_is_said_with_the_number_judged(tmp_path: Path) -> None:
    # covers: ACD-600c-5
    # angle: boundary
    store = h.project(tmp_path)
    for parent in (CLOSABLE, BLOCKED):
        store.record(parent, level="L1", work_status="todo", covered_by=[parent + "-1"])
        store.record(parent + "-1", work_status="todo")

    proc = f.run_command(store.root, f.args_for(store.ac_root, store.test_root))

    assert proc.returncode == 0, f"{proc.stdout!r} {proc.stderr!r}"
    assert f.NONE_CLOSABLE.search(proc.stdout), proc.stdout
    assert f.judged_counts(proc.stdout) == [2], proc.stdout
    assert f.named_ids(proc.stdout) == set(), proc.stdout


@pytest.mark.shared_layout_reader
def test_deployed_command_judges_parents_from_the_built_layout(
    shared_reference_layout: Path, tmp_path: Path
) -> None:
    # covers: ACD-600c-5
    # angle: deployed
    deployed = sorted(shared_reference_layout.rglob("find_closable_parents.py"))
    assert deployed, "find_closable_parents.py is not in the deployed layout"
    store, _log = _store(tmp_path)

    proc = f.run_command(store.root, f.args_for(store.ac_root, store.test_root), deployed[0])

    assert proc.returncode == 0, f"{proc.stdout!r} {proc.stderr!r}"
    assert "ModuleNotFoundError" not in proc.stderr, proc.stderr
    _assert_names_both(f.slashes(proc.stdout))
