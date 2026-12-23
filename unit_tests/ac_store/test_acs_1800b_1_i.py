"""
MODULE: unit_tests/ac_store/test_acs_1800b_1_i.py
GOAL: Red tests for ACS-1800b-1-i - a run killed mid-write leaves the original
    intact, and its leftover temporary copy is never read as a record.

The kill is a real SIGKILL of the real command (via the test-owned seam runner)
at STAGE_BEFORE_SWAP, the one point where a complete temporary copy sits beside
an unreplaced record.  Fixture: frozen real record ACS-200e, LF and CRLF.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "scripts" / "ac_store"))

from _ac_record_1800b_support import NAMES, final_loads, killed_state, listing, run_cli  # noqa: E402
from _ac_record_support import answer_of, store_dir  # noqa: E402

REQUEST = ("set-field", "--id", "ACS-200e", "--field", "work_status", "--value-json", '"in_progress"')


@pytest.mark.parametrize("name", NAMES)
def test_killed_writer_leaves_the_record_byte_identical(tmp_path, name):
    # covers: ACS-1800b-1-i
    # angle: reachability
    """AC-1-i: after SIGKILL at before_swap the record equals the original and a complete copy is left beside it."""
    path, raw, leftovers = killed_state(tmp_path, name)
    assert path.read_bytes() == raw
    assert len(leftovers) == 1, leftovers
    assert leftovers[0].startswith(".") and not leftovers[0].endswith(".yaml"), leftovers


@pytest.mark.parametrize("name", NAMES)
def test_lookup_by_id_finds_exactly_one_record_with_a_leftover_copy_present(tmp_path, name):
    # covers: ACS-1800b-1-i
    # angle: discrimination
    """AC-1-i: with the leftover present the lookup is not refused_duplicate_id and names the original file.

    Wrong versions caught: name the temporary copy so it ends in .yaml; match store files by a
    glob that also catches dot-prefixed temporary copies.
    """
    path, _raw, leftovers = killed_state(tmp_path, name)
    assert leftovers, "the killed run left no temporary copy to test against"
    answer = answer_of(run_cli(tmp_path, *REQUEST))
    assert answer["outcome"] != "refused_duplicate_id", answer
    assert answer["outcome"] == "landed", answer
    assert answer["record_path"].endswith(path.name), answer  # ACS-1800c-2: the old "path" key is record_path


@pytest.mark.parametrize("name", NAMES)
def test_done_proof_store_walk_does_not_list_the_leftover_copy_as_a_record(tmp_path, name):
    # covers: ACS-1800b-1-i
    # angle: seam
    """AC-1-i: the real oracle walk (status map and *.yaml stem set) holds only the original record."""
    path, _raw, leftovers = killed_state(tmp_path, name)
    assert leftovers, "the killed run left no temporary copy to walk past"
    import done_proof

    root = store_dir(tmp_path)
    status_map = done_proof._build_ac_status_map(root)
    assert set(status_map) == {"ACS-200e"}, sorted(status_map)
    stems = frozenset(p.stem for p in root.rglob("*.yaml"))
    assert stems == frozenset({"ACS-200e"}), sorted(stems)
    assert all(left not in {p.name for p in root.rglob("*.yaml")} for left in leftovers)
    assert path.exists()


@pytest.mark.parametrize("name", NAMES)
def test_next_change_lands_after_a_killed_run(tmp_path, name):
    # covers: ACS-1800b-1-i
    # angle: criterion
    """AC-1-i: re-running the same request lands (the killed run's lock is an OS lock and is gone)."""
    path, _raw, leftovers = killed_state(tmp_path, name)
    assert leftovers, "the killed run left no temporary copy"
    proc = run_cli(tmp_path, *REQUEST)
    answer = answer_of(proc)
    assert answer["outcome"] == "landed", answer
    assert proc.returncode == 0
    assert final_loads(path)["work_status"] == "in_progress"


@pytest.mark.parametrize("name", NAMES)
def test_next_run_removes_the_stale_temporary_copy_of_that_record_only(tmp_path, name):
    # covers: ACS-1800b-1-i
    # angle: real_artifact
    """AC-1-i: the next run removes ACS-200e's stale copy and leaves a planted copy of another record alone."""
    path, _raw, leftovers = killed_state(tmp_path, name)
    assert len(leftovers) == 1, leftovers
    other = path.parent / ".SOME-OTHER-RECORD.yaml.abc123.tmp"
    other.write_bytes(b"not a record of ours")
    answer = answer_of(run_cli(tmp_path, *REQUEST))
    assert answer["outcome"] == "landed", answer
    assert listing(path.parent) == sorted([path.name, other.name]), listing(path.parent)
    assert other.read_bytes() == b"not a record of ours"
