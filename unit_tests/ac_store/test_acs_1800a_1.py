"""
MODULE: unit_tests/ac_store/test_acs_1800a_1.py
GOAL: Red tests for ACS-1800a-1 - the AC-record writer finds the record to change
    from its loaded top-level id alone, never from a caller-supplied path.

Fixtures are frozen byte copies of the real records ACS-200e and BO-202 at their
store-relative locations (LF and CRLF).  The writer is reached through its real
command (subprocess) or its module entry.  To go green, scripts/ac_store/ac_record.py
must exist with set_field / add_item / main(argv) as ACS-1800a-1's it_requirements say.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_support import (  # noqa: E402
    SCRIPTS_AC_STORE,
    STORE_REL,
    answer_of,
    frozen,
    load,
    make_store,
    run_cli,
    set_field,
    snapshot,
    store_dir,
    variant,
)


def _two_record_store(tmp_path: Path, name: str):
    raw = {i: variant(frozen(i), name) for i in ("ACS-200e", "BO-202")}
    return make_store(tmp_path, raw), raw


@pytest.mark.parametrize("name", ["lf", "crlf"])
def test_cli_set_field_changes_only_the_record_whose_loaded_id_matches(tmp_path, name):
    # covers: ACS-1800a-1
    # angle: reachability
    """AC-1: the file whose own top-level id is ACS-200e now reads work_status in_progress."""
    paths, _ = _two_record_store(tmp_path, name)
    proc = run_cli(
        tmp_path, "set-field", "--id", "ACS-200e", "--field", "work_status", "--value-json", '"in_progress"'
    )
    answer = answer_of(proc)
    assert proc.returncode == 0, proc.stderr
    assert answer["outcome"] == "landed", answer
    assert load(paths["ACS-200e"].read_bytes())["work_status"] == "in_progress"


@pytest.mark.parametrize("name", ["lf", "crlf"])
def test_set_field_lands_on_frozen_real_record_and_reads_back_from_disk(tmp_path, monkeypatch, name):
    # covers: ACS-1800a-1
    # angle: real_artifact
    """AC-1: set_field in process lands on the frozen real record; yaml re-read shows in_progress."""
    paths, _ = _two_record_store(tmp_path, name)
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(SCRIPTS_AC_STORE))
    import ac_record

    answer = ac_record.set_field("ACS-200e", "work_status", "in_progress")
    assert answer["outcome"] == "landed", answer
    assert load(paths["ACS-200e"].read_bytes())["work_status"] == "in_progress"


@pytest.mark.parametrize("name", ["lf", "crlf"])
def test_neighbour_record_bo_202_is_byte_identical_after_a_change(tmp_path, name):
    # covers: ACS-1800a-1
    # angle: criterion
    """AC-1: the BO-202 file is byte-identical to before."""
    paths, raw = _two_record_store(tmp_path, name)
    _, answer = set_field(tmp_path, "ACS-200e", "work_status", "in_progress")
    assert answer["outcome"] == "landed", answer
    assert paths["BO-202"].read_bytes() == raw["BO-202"]
    assert paths["ACS-200e"].read_bytes() != raw["ACS-200e"]


def test_unknown_id_is_refused_naming_the_id(tmp_path):
    # covers: ACS-1800a-1
    # angle: criterion
    """AC-1: the answer is a refusal that names ACS-9999z as an unknown id."""
    _two_record_store(tmp_path, "lf")
    _, answer = set_field(tmp_path, "ACS-9999z", "work_status", "in_progress")
    assert answer["outcome"] == "refused_unknown_id", answer
    assert "ACS-9999z" in answer["reason"]


def test_unknown_id_leaves_every_store_file_byte_identical(tmp_path):
    # covers: ACS-1800a-1
    # angle: criterion
    """AC-1: every file in the store is byte-identical to before."""
    _two_record_store(tmp_path, "lf")
    before = snapshot(store_dir(tmp_path))
    _, answer = set_field(tmp_path, "ACS-9999z", "work_status", "in_progress")
    assert answer["outcome"] == "refused_unknown_id", answer
    assert snapshot(store_dir(tmp_path)) == before


def _duplicate_store(tmp_path: Path):
    paths, raw = _two_record_store(tmp_path, "lf")
    copy = store_dir(tmp_path) / "ZZ-copy.yaml"
    copy.write_bytes(raw["ACS-200e"])
    return paths, copy, raw


def test_duplicate_loaded_id_under_another_file_name_is_refused_naming_both_files(tmp_path):
    # covers: ACS-1800a-1
    # angle: discrimination
    """AC-1: ZZ-copy.yaml carries id ACS-200e; refused_duplicate_id names both store-relative paths.

    Wrong versions caught: match by file name (finds one file and lands); take the
    first match and ignore the second.
    """
    _, _, _ = _duplicate_store(tmp_path)
    _, answer = set_field(tmp_path, "ACS-200e", "work_status", "in_progress")
    assert answer["outcome"] == "refused_duplicate_id", answer
    assert STORE_REL["ACS-200e"] in answer["reason"]
    assert "ZZ-copy.yaml" in answer["reason"]


def test_duplicate_id_refusal_changes_neither_file(tmp_path):
    # covers: ACS-1800a-1
    # angle: criterion
    """AC-1: neither file changes."""
    paths, copy, raw = _duplicate_store(tmp_path)
    _, answer = set_field(tmp_path, "ACS-200e", "work_status", "in_progress")
    assert answer["outcome"] == "refused_duplicate_id", answer
    assert paths["ACS-200e"].read_bytes() == raw["ACS-200e"]
    assert copy.read_bytes() == raw["ACS-200e"]


def test_request_carrying_a_record_location_is_refused_as_input_not_accepted(tmp_path, monkeypatch):
    # covers: ACS-1800a-1
    # angle: criterion
    """AC-1: a request carrying a record location is refused as an input not accepted, as one JSON answer."""
    paths, _ = _two_record_store(tmp_path, "lf")
    proc = run_cli(
        tmp_path, "set-field", "--id", "ACS-200e", "--field", "work_status",
        "--value-json", '"in_progress"', "--path", str(paths["BO-202"]),
    )
    answer = answer_of(proc)
    assert answer["outcome"] == "refused_input_not_accepted", answer
    assert "path" in answer["reason"] and "work_status" in answer["reason"]
    assert not proc.stdout.lstrip().startswith("usage"), proc.stdout
    assert json.loads(proc.stdout.strip()) == answer

    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(SCRIPTS_AC_STORE))
    import ac_record

    in_process = ac_record.set_field(
        "ACS-200e", "work_status", "in_progress", path=str(paths["BO-202"])
    )
    assert in_process["outcome"] == "refused_input_not_accepted", in_process


def test_input_not_accepted_refusal_changes_no_store_file(tmp_path):
    # covers: ACS-1800a-1
    # angle: criterion
    """AC-1: no file in the store changes after the unaccepted-input request."""
    paths, _ = _two_record_store(tmp_path, "lf")
    before = snapshot(store_dir(tmp_path))
    proc = run_cli(
        tmp_path, "set-field", "--id", "ACS-200e", "--field", "work_status",
        "--value-json", '"in_progress"', "--path", str(paths["BO-202"]),
    )
    assert answer_of(proc)["outcome"] == "refused_input_not_accepted"
    assert snapshot(store_dir(tmp_path)) == before
