"""
MODULE: unit_tests/ac_store/test_acs_1800a_2_ii.py
GOAL: Red tests for ACS-1800a-2-ii - a missing key is appended at the end of the
    record, a clip-chomped last value makes the insert a refusal, and a field the
    store schema does not define is refused (fields come from config/ac_store_schema.json).

Fixture: the frozen real record ACD-1401 (no top-level work_status), LF and CRLF.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_support import (  # noqa: E402
    copy_install_layout,
    ending_of,
    frozen,
    one_record,
    run_cli,
    answer_of,
    set_field,
    split_lines,
    variant,
)

NAMES = ["lf", "crlf"]
NEW = b"work_status: in_progress"


def _first_ending(raw: bytes) -> bytes:
    return ending_of(split_lines(raw)[0])


@pytest.mark.parametrize("name", NAMES)
def test_cli_adds_one_work_status_line_at_the_end_of_acd_1401(tmp_path, name):
    # covers: ACS-1800a-2-ii
    # angle: reachability
    """AC-2-ii: exactly one line 'work_status: in_progress' is added after the last line; nothing else changes."""
    path, raw = one_record(tmp_path, "ACD-1401", name)
    proc, answer = set_field(tmp_path, "ACD-1401", "work_status", "in_progress")
    assert proc.returncode == 0, proc.stderr
    assert answer["outcome"] == "landed", answer
    after = path.read_bytes()
    assert after.startswith(raw)
    added = split_lines(after[len(raw):])
    assert [ln.rstrip(b"\r\n") for ln in added] == [NEW]


@pytest.mark.parametrize("name", NAMES)
def test_added_line_takes_the_ending_of_the_first_line(tmp_path, name):
    # covers: ACS-1800a-2-ii
    # angle: criterion
    """AC-2-ii: the added line ends with the line ending of the file's first line (asserted on bytes)."""
    path, raw = one_record(tmp_path, "ACD-1401", name)
    _, answer = set_field(tmp_path, "ACD-1401", "work_status", "in_progress")
    assert answer["outcome"] == "landed", answer
    expected = b"\r\n" if name == "crlf" else b"\n"
    assert path.read_bytes().endswith(NEW + expected)


@pytest.mark.parametrize("name", NAMES)
def test_last_line_without_ending_gains_the_same_ending_and_nothing_else_changes(tmp_path, name):
    # covers: ACS-1800a-2-ii
    # angle: boundary
    """AC-2-ii: an old last line without an ending gains the first line's ending; no other original byte changes."""
    full = variant(frozen("ACD-1401"), name)
    ending = _first_ending(full)
    assert full.endswith(ending)
    stripped = full[: -len(ending)]
    path, _ = one_record(tmp_path, "ACD-1401", name, data=frozen("ACD-1401")[:-1])
    assert path.read_bytes() == stripped
    _, answer = set_field(tmp_path, "ACD-1401", "work_status", "in_progress")
    assert answer["outcome"] == "landed", answer
    assert path.read_bytes() == stripped + ending + NEW + ending


@pytest.mark.parametrize("name", NAMES)
def test_every_original_byte_before_the_added_line_is_unchanged(tmp_path, name):
    # covers: ACS-1800a-2-ii
    # angle: real_artifact
    """AC-2-ii: the written file read back from disk starts with every original byte."""
    path, raw = one_record(tmp_path, "ACD-1401", name)
    _, answer = set_field(tmp_path, "ACD-1401", "work_status", "in_progress")
    assert answer["outcome"] == "landed", answer
    result = path.read_bytes()
    assert len(result) > len(raw) and result.startswith(raw)


def _clip_chomped(tmp_path: Path, name: str):
    lines = frozen("ACD-1401").split(b"\n")
    kept = [ln for ln in lines[:-1] if not ln.startswith(b"notes:")]
    data = b"\n".join(kept) + b"\nnotes: |\n  Authored by quick-fix, the value ends without a newline"
    return one_record(tmp_path, "ACD-1401", name, data=data)


@pytest.mark.parametrize("name", NAMES)
def test_clip_chomped_last_value_without_final_newline_is_refused_naming_notes(tmp_path, name):
    # covers: ACS-1800a-2-ii
    # angle: failure
    """AC-2-ii: adding the key would change notes; refused_candidate_check names notes."""
    _clip_chomped(tmp_path, name)
    _, answer = set_field(tmp_path, "ACD-1401", "work_status", "in_progress")
    assert answer["outcome"] == "refused_candidate_check", answer
    assert "notes" in answer["reason"]
    assert "notes" in answer["differing_fields"]


@pytest.mark.parametrize("name", NAMES)
def test_clip_chomp_and_unknown_field_refusals_leave_the_file_byte_identical(tmp_path, name):
    # covers: ACS-1800a-2-ii
    # angle: criterion
    """AC-2-ii: the notes refusal and the work_stauts refusal both leave the file byte-identical."""
    path, raw = _clip_chomped(tmp_path, name)
    _, first = set_field(tmp_path, "ACD-1401", "work_status", "in_progress")
    assert first["outcome"] == "refused_candidate_check", first
    assert path.read_bytes() == raw
    path2, raw2 = one_record(tmp_path / "second", "ACD-1401", name)
    _, second = set_field(tmp_path / "second", "ACD-1401", "work_stauts", "in_progress")
    assert second["outcome"] == "refused_unknown_field", second
    assert path2.read_bytes() == raw2


def test_misspelt_field_work_stauts_is_refused_as_unknown_field(tmp_path):
    # covers: ACS-1800a-2-ii
    # angle: criterion
    """AC-2-ii: work_stauts is refused as an unknown field; the field list comes from the install's schema copy."""
    path, raw = one_record(tmp_path, "ACD-1401", "lf")
    _, answer = set_field(tmp_path, "ACD-1401", "work_stauts", "in_progress")
    assert answer["outcome"] == "refused_unknown_field", answer
    assert "work_stauts" in answer["reason"]
    assert path.read_bytes() == raw

    # The known-field list is read from config/ac_store_schema.json at the writer's own
    # install location: an install whose schema copy has one more property accepts it.
    install = tmp_path / "install"
    copied_cli = copy_install_layout(install, extra_schema_property="zz_extra_field")
    repo = tmp_path / "repo2"
    path2, _ = one_record(repo, "ACD-1401", "lf")
    refused = answer_of(run_cli(repo, "set-field", "--id", "ACD-1401", "--field", "zz_extra_field",
                                "--value-json", '"x"'))
    assert refused["outcome"] == "refused_unknown_field", refused
    accepted = answer_of(run_cli(repo, "set-field", "--id", "ACD-1401", "--field", "zz_extra_field",
                                 "--value-json", '"x"', cli=copied_cli))
    assert accepted["outcome"] == "landed", accepted
    assert b"zz_extra_field" in path2.read_bytes()
