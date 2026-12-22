"""
MODULE: unit_tests/ac_store/test_acs_1800d_1.py
GOAL: Red tests for ACS-1800d-1 - the protected-field list lives in one readable place
    (config/ac_record_protected_fields.json) and the writer obeys whatever it says.
    Fixture: frozen real record ACS-200e, LF and CRLF.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800d_support import (  # noqa: E402
    NAMES, answer_of, authority_module, install_copy, load, one, refusal_names, run_cli, set_args,
)

ROLE = "requirement_defining_role"
NOTES_VALUE = "A note changed under the pairing control."


def _entries() -> dict[str, dict]:
    """The shipped list read through the writer's own reader, keyed by field (one entry per field)."""
    entries = authority_module().load_protected_fields()
    fields = [e["field"] for e in entries]
    assert len(fields) == len(set(fields)), f"a field is listed twice: {fields}"
    return {e["field"]: e for e in entries}


def _add_notes(list_path: Path) -> None:
    data = json.loads(list_path.read_text(encoding="utf-8"))
    data["protected"].append({"field": "notes", "values": "any", "requires": ROLE, "reason": "temporary test entry"})
    list_path.write_text(json.dumps(data), encoding="utf-8")


def _notes_refused(tmp_path: Path, name: str):
    root = tmp_path / "root"
    root.mkdir(parents=True)
    path, raw = one(root, "ACS-200e", name)
    cli = install_copy(tmp_path / "install", mutate=_add_notes)
    proc = run_cli(root, *set_args("ACS-200e", "notes", NOTES_VALUE), cli=cli)
    return path, raw, proc


def test_shipped_list_holds_criteria_title_req_status_and_depends_on_for_a_requirement_defining_role():
    # covers: ACS-1800d-1
    # angle: real_artifact
    """AC-1: the shipped list, read by the writer's own reader, protects the four ACS-400b fields."""
    entries = _entries()
    for field in ("criteria", "title", "req_status", "depends_on"):
        assert field in entries, f"{field} missing from the shipped list"
        assert entries[field]["requires"] == ROLE, entries[field]
        assert entries[field]["values"] == "any", entries[field]


def test_shipped_list_protects_test_required_and_test_rationale(tmp_path):
    # covers: ACS-1800d-1
    # angle: discrimination
    """AC-1: test_required (every value, IT PO decision) and test_rationale each need a requirement-defining role.

    Wrong versions caught: dropping either entry, narrowing test_required to false only, or
    requiring a weaker authority.
    """
    root = tmp_path / "root"
    root.mkdir()
    path, raw = one(root, "ACS-200e", "lf")
    for field, value in (("test_required", False), ("test_rationale", "Waived by nobody in particular.")):
        answer = answer_of(run_cli(root, *set_args("ACS-200e", field, value)))
        assert answer["outcome"] == "refused_no_authority", (field, answer)
        assert refusal_names(answer, field), answer
    assert path.read_bytes() == raw
    entries = _entries()
    for field in ("test_required", "test_rationale"):
        assert field in entries, f"{field} missing from the shipped list (done-waiver channel reopens)"
        assert entries[field]["requires"] == ROLE, entries[field]
        assert entries[field]["values"] == "any", entries[field]


def test_shipped_list_gates_readiness_approved_on_a_persons_approval():
    # covers: ACS-1800d-1
    # angle: criterion
    """AC-1: readiness is gated for the value approved, by person_approval."""
    entry = _entries()["readiness"]
    assert entry["values"] == ["approved"], entry
    assert entry["requires"] == "person_approval", entry


def test_shipped_list_gates_work_status_done_on_a_passing_done_proof():
    # covers: ACS-1800d-1
    # angle: criterion
    """AC-1: work_status is gated for the value done, by done_proof."""
    entry = _entries()["work_status"]
    assert entry["values"] == ["done"], entry
    assert entry["requires"] == "done_proof", entry


@pytest.mark.parametrize("name", NAMES)
def test_writer_obeys_a_temporary_list_that_adds_notes(tmp_path, name):
    # covers: ACS-1800d-1
    # angle: reachability
    """AC-1: the copied writer, reading a copied list that adds notes, refuses notes with no evidence.

    Wrong versions caught: hard-coded field names in the writer; a gate that always allows.
    """
    _path, _raw, proc = _notes_refused(tmp_path, name)
    answer = answer_of(proc)
    assert answer["outcome"] == "refused_no_authority", answer
    assert refusal_names(answer, "notes", "requirement"), answer
    assert proc.returncode == 2, proc.stderr


@pytest.mark.parametrize("name", NAMES)
def test_notes_refusal_leaves_the_file_byte_identical(tmp_path, name):
    # covers: ACS-1800d-1
    # angle: criterion
    """AC-1: the file is byte-identical after the refused notes request (refusal precedes any write)."""
    path, raw, proc = _notes_refused(tmp_path, name)
    assert answer_of(proc)["outcome"] == "refused_no_authority"
    assert path.read_bytes() == raw


@pytest.mark.parametrize("name", NAMES)
def test_notes_lands_under_the_shipped_list_as_the_pairing_control(tmp_path, name):
    # covers: ACS-1800d-1
    # angle: criterion
    """AC-1: in the same run the shipped list lets the same notes request land, so the refusal came from the copy."""
    _path, _raw, refused = _notes_refused(tmp_path / "temporary", name)
    assert answer_of(refused)["outcome"] == "refused_no_authority"
    shipped_root = tmp_path / "shipped"
    shipped_root.mkdir()
    path, _ = one(shipped_root, "ACS-200e", name)
    answer = answer_of(run_cli(shipped_root, *set_args("ACS-200e", "notes", NOTES_VALUE)))
    assert answer["outcome"] == "landed", answer
    assert load(path.read_bytes())["notes"] == NOTES_VALUE


def _delete(list_path: Path) -> None:
    list_path.unlink()


def _malformed(list_path: Path) -> None:
    list_path.write_text('{"schema": "ac_record.protected_fields.v1", "protected": [', encoding="utf-8")


def _unknown_kind(list_path: Path) -> None:
    data = json.loads(list_path.read_text(encoding="utf-8"))
    data["protected"][0]["requires"] = "a_kind_nobody_defined"
    list_path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("mutation", [_delete, _malformed, _unknown_kind], ids=["missing", "malformed", "unknown_kind"])
@pytest.mark.parametrize("name", NAMES)
def test_missing_or_malformed_protected_list_fails_closed(tmp_path, name, mutation):
    # covers: ACS-1800d-1
    # angle: failure
    """AC-1: a missing, malformed or unknown-kind list answers internal_error naming the list; record unchanged.

    Wrong version caught: reading a missing list as an empty list (an unprotected request would land).
    """
    root = tmp_path / "root"
    root.mkdir()
    path, raw = one(root, "ACS-200e", name)
    cli = install_copy(tmp_path / "install", mutate=mutation)
    proc = run_cli(root, *set_args("ACS-200e", "work_status", "in_progress"), cli=cli)
    answer = answer_of(proc)
    assert answer["outcome"] == "internal_error", answer
    assert refusal_names(answer, "ac_record_protected_fields"), answer
    assert path.read_bytes() == raw
