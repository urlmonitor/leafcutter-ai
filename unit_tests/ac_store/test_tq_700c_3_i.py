"""TQ-700c-3-i: a covers tag naming a requirement the store does not hold is reported, never dropped."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700c3_support as C  # noqa: E402
import _tq700g1_support as S  # noqa: E402


def _orphan_answer(layout, tmp_path):
    root = S.make_project(tmp_path / "proj", {"test_orphan.py": C.orphan_source()})
    store = C.write_store(tmp_path, {C.TODO_ID: "todo"})
    return C.run(layout, root, store, "tests/test_orphan.py")


@pytest.mark.shared_layout_reader
def test_covers_tag_naming_an_unknown_ac_is_listed_as_not_in_store(
        shared_reference_layout, tmp_path):
    # covers: TQ-700c-3-i
    # angle: failure
    """AC-1: test_orphan covers FX-999z-9 with not_in_store and FX-100a-1 with todo."""
    _, answer = _orphan_answer(shared_reference_layout, tmp_path)
    orphan = C.by_function(answer)["test_orphan"]
    assert C.covers_map(orphan) == {C.ORPHAN_ID: C.NOT_IN_STORE, C.TODO_ID: "todo"}, orphan["covers"]


@pytest.mark.shared_layout_reader
def test_unknown_ac_is_neither_omitted_nor_given_a_made_up_status(
        shared_reference_layout, tmp_path):
    # covers: TQ-700c-3-i
    # angle: boundary
    """AC-2: FX-999z-9 stays in covers, exactly once, with work_status exactly not_in_store."""
    _, answer = _orphan_answer(shared_reference_layout, tmp_path)
    covers = C.by_function(answer)["test_orphan"]["covers"]
    entries = [c for c in covers if c["ac_id"] == C.ORPHAN_ID]
    assert len(entries) == 1, covers
    assert entries[0]["work_status"] == C.NOT_IN_STORE, entries
    assert len(covers) == 2, covers


@pytest.mark.shared_layout_reader
def test_orphan_covers_tag_is_reachable_from_the_step(shared_reference_layout, tmp_path):
    # covers: TQ-700c-3-i
    # angle: reachability
    """AC-3: the deployed step run as a subprocess prints the not_in_store entry on stdout and
    still reports the run's own outcome (passed) - the orphan id is a fact, not a failure."""
    proc, answer = _orphan_answer(shared_reference_layout, tmp_path)
    assert f'"{C.NOT_IN_STORE}"' in proc.stdout, proc.stdout
    assert C.covers_map(C.by_function(answer)["test_orphan"])[C.ORPHAN_ID] == C.NOT_IN_STORE
    assert answer["outcome"] == "passed", answer
    assert proc.returncode == S.EXIT_STATUS["passed"], proc.stderr
