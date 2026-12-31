"""
MODULE: unit_tests/ac_store/test_acs_1800f_1.py
GOAL: Red tests for ACS-1800f-1 - a landed change names its parent record by id and by location.
    Fixture: frozen real records ACS-1100a-4 and ACS-1100a-4-i (LF and CRLF) in a temporary store;
    the real command is run as a subprocess.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800f_support import (  # noqa: E402
    CHILD_ID,
    ENDINGS,
    PARENT_ID,
    assert_no_absolute_path,
    make_family,
    record_file,
    run_cmd,
    set_args,
    store_rel,
)


@pytest.mark.parametrize("ending", ENDINGS)
def test_cli_landed_change_on_a_child_names_its_parent_in_the_answer(tmp_path, ending):
    # covers: ACS-1800f-1
    # angle: reachability
    """AC-1: the real command lands work_status in_progress on the child and the answer carries a parent object."""
    root = make_family(tmp_path, ending)
    proc, answer = run_cmd(root, set_args(CHILD_ID, "work_status", "in_progress"))
    assert proc.returncode == 0, (proc.returncode, answer)
    assert answer["outcome"] == "landed", answer
    parent = answer.get("parent")
    assert isinstance(parent, dict), f"the landed answer names no parent object: {answer}"
    assert parent.get("outcome") == "found", parent


@pytest.mark.parametrize("ending", ENDINGS)
def test_answer_parent_is_found_with_id_and_store_relative_path(tmp_path, ending):
    # covers: ACS-1800f-1
    # angle: criterion
    """AC-1: answer.parent is found, id ACS-1100a-4, path the parent's store-relative POSIX location."""
    root = make_family(tmp_path, ending)
    _, answer = run_cmd(root, set_args(CHILD_ID, "work_status", "in_progress"))
    assert answer["outcome"] == "landed", answer
    parent = answer.get("parent") or {}
    assert parent.get("outcome") == "found", answer
    assert parent.get("id") == PARENT_ID
    assert parent.get("path") == store_rel(PARENT_ID)
    assert set(parent) >= {"outcome", "id", "path", "reason"}, parent
    assert_no_absolute_path(answer, root)


@pytest.mark.parametrize("ending", ENDINGS)
def test_answer_record_path_is_the_changed_records_store_relative_location(tmp_path, ending):
    # covers: ACS-1800f-1
    # angle: criterion
    """AC-1: answer.record_path is the child's store-relative POSIX path, with no leading slash or drive letter."""
    root = make_family(tmp_path, ending)
    _, answer = run_cmd(root, set_args(CHILD_ID, "work_status", "in_progress"))
    assert answer["outcome"] == "landed", answer
    assert answer["record_path"] == store_rel(CHILD_ID)
    assert not answer["record_path"].startswith("/")
    assert ":" not in answer["record_path"].split("/")[0]
    # The parent step must have run for the answer to be complete (not only the pre-existing record_path).
    assert (answer.get("parent") or {}).get("outcome") == "found", answer


@pytest.mark.parametrize("ending", ENDINGS)
def test_parent_file_is_byte_identical_after_naming_it(tmp_path, ending):
    # covers: ACS-1800f-1
    # angle: real_artifact
    """AC-1: ACS-1100a-4 bytes are equal before and after the change that names it as parent."""
    root = make_family(tmp_path, ending)
    parent_file = record_file(root, PARENT_ID)
    before = parent_file.read_bytes()
    _, answer = run_cmd(root, set_args(CHILD_ID, "work_status", "in_progress"))
    assert answer["outcome"] == "landed", answer
    assert (answer.get("parent") or {}).get("id") == PARENT_ID, f"the parent was not named: {answer}"
    assert parent_file.read_bytes() == before, "naming the parent must never write it"


@pytest.mark.parametrize("ending", ENDINGS)
def test_parent_is_named_for_a_notes_change_too(tmp_path, ending):
    # covers: ACS-1800f-1
    # angle: discrimination
    """AC-1: setting notes (a field outside the tree) still names parent ACS-1100a-4 with its location.

    Wrong versions caught: naming the parent only when a tree-shaped field changes; a private copy of the derivation.
    """
    root = make_family(tmp_path, ending)
    _, answer = run_cmd(root, set_args(CHILD_ID, "notes", "a note that does not concern the tree"))
    assert answer["outcome"] == "landed", answer
    parent = answer.get("parent") or {}
    assert parent.get("outcome") == "found", answer
    assert parent.get("id") == PARENT_ID
    assert parent.get("path") == store_rel(PARENT_ID)
    # Control: a tree-shaped field names the same parent, so the notes case is not passing for another reason.
    _, control = run_cmd(root, set_args(CHILD_ID, "work_status", "in_progress"))
    assert (control.get("parent") or {}).get("id") == PARENT_ID, control
    # A notes change on a compound-prefix id: the parent id is the store's one derivation
    # (KM-ADM-100a -> KM-ADM-100), which a private copy stripping the last hyphen segment gets wrong.
    # Its explicit parent field is dropped so the derivation, not the field, decides the id.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "ac_store"))
    from ac_parent_id import derive_parent_id
    lone = _lone_record(tmp_path / "compound", "KM-ADM-100a", ending, drop_parent_field=True)
    _, compound = run_cmd(lone, set_args("KM-ADM-100a", "notes", "a note"))
    assert compound["outcome"] == "landed", compound
    assert (compound.get("parent") or {}).get("id") == derive_parent_id("KM-ADM-100a") == "KM-ADM-100", compound


def _lone_record(tmp_path, ac_id, ending, *, drop_parent_field=False):
    """A store holding only the frozen real record *ac_id* (no parent file), in its own folder.

    *drop_parent_field* removes the record's top-level ``parent:`` line, so the parent id can only
    come from the id derivation: an explicit field wins over it (ACS-1800f-1-i) and would hide it.
    """
    from _ac_record_support import frozen, variant
    data = frozen(ac_id)
    if drop_parent_field:
        kept = [line for line in data.split(b"\n") if not line.startswith(b"parent:")]
        assert len(kept) == data.count(b"\n"), f"{ac_id} has no single top-level parent line to drop"
        data = b"\n".join(kept)
    root = tmp_path / "repo"
    path = root / "docs" / "acceptance-criteria" / "km-admin" / f"{ac_id}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(variant(data, ending))
    return root


@pytest.mark.parametrize("ending", ENDINGS)
@pytest.mark.parametrize("ac_id", ["KM-ADM-100a", "KM-ADM-005"])
def test_answer_parent_id_is_what_the_stores_derive_parent_id_returns(tmp_path, ending, ac_id):
    # covers: ACS-1800f-1
    # angle: discrimination
    """AC-1: the answer's parent id equals ac_parent_id.derive_parent_id(id), on ids where a private rsplit copy differs.

    Both records have their explicit parent field dropped, so only the derivation can supply the id (an
    explicit field wins over it, ACS-1800f-1-i). KM-ADM-100a (L1, compound prefix): derive_parent_id gives
    KM-ADM-100, a copy that strips the last hyphen segment gives KM-ADM. KM-ADM-005 (L2):
    derive_parent_id gives None, such a copy gives KM.
    Wrong version caught: deriving the parent with a private copy of the derivation.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "ac_store"))
    from ac_parent_id import derive_parent_id
    expected = derive_parent_id(ac_id)
    assert expected != (ac_id.rsplit("-", 1)[0] if ac_id.count("-") > 1 else None), "fixture id must discriminate"
    root = _lone_record(tmp_path, ac_id, ending, drop_parent_field=True)
    proc, answer = run_cmd(root, set_args(ac_id, "notes", "a note"))
    assert answer["outcome"] == "landed", (proc.returncode, answer)
    parent = answer.get("parent")
    assert isinstance(parent, dict), answer
    assert parent.get("id") == expected, parent
    if expected is None:
        assert parent.get("outcome") != "found", parent
