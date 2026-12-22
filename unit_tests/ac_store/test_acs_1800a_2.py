"""
MODULE: unit_tests/ac_store/test_acs_1800a_2.py
GOAL: Red tests for ACS-1800a-2 - only the real top-level key changes, never a
    look-alike inside prose, and a duplicated key is refused as an answer.

Fixture: the frozen real record BO-202 (criteria prose quotes "work_status: todo"
above the real key; notes prose below it quotes "work_status: done"), LF and CRLF.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_parity import assert_parity  # noqa: E402
from _ac_record_support import (  # noqa: E402
    ending_of,
    key_line_index,
    load,
    one_record,
    set_field,
    split_lines,
)

NAMES = ["lf", "crlf"]


@pytest.mark.parametrize("name", NAMES)
def test_cli_sets_the_real_top_level_work_status_on_frozen_bo_202(tmp_path, name):
    # covers: ACS-1800a-2
    # angle: reachability
    """AC-2: the top-level work_status line reads 'work_status: in_progress'."""
    path, raw = one_record(tmp_path, "BO-202", name)
    idx = key_line_index(raw, "work_status")
    proc, answer = set_field(tmp_path, "BO-202", "work_status", "in_progress")
    assert proc.returncode == 0, proc.stderr
    assert answer["outcome"] == "landed", answer
    lines = split_lines(path.read_bytes())
    assert lines[idx] == b"work_status: in_progress" + ending_of(split_lines(raw)[idx])


@pytest.mark.parametrize("name", NAMES)
def test_prose_lines_naming_work_status_are_byte_identical_after_the_change(tmp_path, name):
    # covers: ACS-1800a-2
    # angle: discrimination
    """AC-2: every prose line holding the text work_status is byte-identical; only the key line differs.

    Wrong versions caught: revert the fix; replace the first work_status text in
    the file; match the key by substring.
    """
    path, raw = one_record(tmp_path, "BO-202", name)
    idx = key_line_index(raw, "work_status")
    _, answer = set_field(tmp_path, "BO-202", "work_status", "in_progress")
    assert answer["outcome"] == "landed", answer
    before, after = split_lines(raw), split_lines(path.read_bytes())
    assert len(before) == len(after)
    prose = [i for i, line in enumerate(before) if b"work_status" in line and i != idx]
    assert len(prose) >= 2, "the real record must carry prose look-alikes above and below the key"
    assert any(i < idx for i in prose) and any(i > idx for i in prose)
    for i in prose:
        assert after[i] == before[i], f"prose line {i} changed"
    assert [i for i in range(len(before)) if before[i] != after[i]] == [idx]

    # A field whose name is a substring of another top-level key: BO-202 carries both
    # `status` and `work_status`.  Matching keys by substring finds two hits for `status`.
    other = tmp_path / "status_substring"
    path2, raw2 = one_record(other, "BO-202", name)
    sidx = key_line_index(raw2, "status")
    _, answer2 = set_field(other, "BO-202", "status", "deprecated")
    assert answer2["outcome"] == "landed", answer2
    before2, after2 = split_lines(raw2), split_lines(path2.read_bytes())
    assert [i for i in range(len(before2)) if before2[i] != after2[i]] == [sidx]
    assert after2[sidx] == b"status: deprecated" + ending_of(before2[sidx])
    assert load(path2.read_bytes())["work_status"] == load(raw2)["work_status"]


@pytest.mark.parametrize("name", NAMES)
def test_criteria_and_notes_load_equal_and_work_status_loads_in_progress(tmp_path, name):
    # covers: ACS-1800a-2
    # angle: real_artifact
    """AC-2: loading afterwards gives work_status in_progress and criteria / notes unchanged."""
    path, raw = one_record(tmp_path, "BO-202", name)
    before = load(raw)
    _, answer = set_field(tmp_path, "BO-202", "work_status", "in_progress")
    assert answer["outcome"] == "landed", answer
    after = load(path.read_bytes())
    assert after["work_status"] == "in_progress"
    assert after["criteria"] == before["criteria"]
    assert after["notes"] == before["notes"]


def _with_second_key(tmp_path: Path, name: str):
    path, raw = one_record(tmp_path, "BO-202", name)
    ending = ending_of(split_lines(raw)[0])
    dup = raw + b"work_status: done" + ending
    path.write_bytes(dup)
    return path, dup


@pytest.mark.parametrize("name", NAMES)
def test_second_column_zero_work_status_key_is_refused_naming_the_key(tmp_path, name):
    # covers: ACS-1800a-2
    # angle: criterion
    """AC-2: the answer is a refusal naming the duplicated key work_status (an answer, not an exception)."""
    _with_second_key(tmp_path, name)
    proc, answer = set_field(tmp_path, "BO-202", "work_status", "in_progress")
    assert answer["outcome"] == "refused_duplicate_key", answer
    assert "work_status" in answer["reason"]
    assert "Traceback" not in proc.stderr


@pytest.mark.parametrize("name", NAMES)
def test_duplicate_key_refusal_leaves_the_file_byte_identical(tmp_path, name):
    # covers: ACS-1800a-2
    # angle: criterion
    """AC-2: the duplicated-key refusal leaves the file byte-identical."""
    path, dup = _with_second_key(tmp_path, name)
    _, answer = set_field(tmp_path, "BO-202", "work_status", "in_progress")
    assert answer["outcome"] == "refused_duplicate_key", answer
    assert path.read_bytes() == dup


def test_ki_acs_20260925_anchored_write_regression_file_runs_against_the_writer(tmp_path):
    # covers: ACS-1800a-2
    # angle: criterion
    """AC-2: test_acs200f_3_mark_ac_done_anchored_write.py, pointed at the writer, passes in full."""
    assert_parity("test_acs200f_3_mark_ac_done_anchored_write", tmp_path)
