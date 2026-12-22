"""
MODULE: unit_tests/ac_store/test_acs_1800a_4.py
GOAL: Red tests for ACS-1800a-4 - line endings, comments, key order and quoting
    outside the changed field survive byte for byte (KI-BO-022 CRLF, KI-BO-003
    whole-document re-serialisation).

Fixtures: frozen real records ACS-200e (LF, all-CRLF and mixed variants) and
ACS-100a-6 (column-0 comments between implemented_by and change_target).
Proof is raw bytes, never loaded values.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_parity import assert_parity  # noqa: E402
from _ac_record_support import (  # noqa: E402
    ending_of,
    frozen,
    key_line_index,
    one_record,
    set_field,
    split_lines,
)

ALL = ["lf", "crlf", "mixed"]


@pytest.mark.parametrize("name", ALL)
def test_bytes_before_and_after_the_work_status_line_survive_in_lf_crlf_and_mixed_variants(tmp_path, name):
    # covers: ACS-1800a-4
    # angle: discrimination
    """AC-4: every byte before and after the work_status line equals the original (bytes, not values).

    Wrong versions caught: revert the fix; read/write in text mode so endings are
    translated; normalise the whole file to the first line's ending.
    """
    path, raw = one_record(tmp_path, "ACS-200e", name)
    k = key_line_index(raw, "work_status")
    proc, answer = set_field(tmp_path, "ACS-200e", "work_status", "in_progress")
    assert proc.returncode == 0, proc.stderr
    assert answer["outcome"] == "landed", answer
    before, after = split_lines(raw), split_lines(path.read_bytes())
    assert len(before) == len(after)
    assert b"".join(after[:k]) == b"".join(before[:k])
    assert b"".join(after[k + 1:]) == b"".join(before[k + 1:])
    assert after[k] != before[k]


@pytest.mark.parametrize("shift", [0, 1])
def test_rewritten_work_status_line_keeps_the_ending_of_the_line_it_replaced(tmp_path, shift):
    # covers: ACS-1800a-4
    # angle: criterion
    """AC-4: in the mixed variant the new key line ends like the replaced one, on an odd and an even line."""
    base = frozen("ACS-200e")
    data = (b"# pad\n" if shift else b"") + base
    path, raw = one_record(tmp_path, "ACS-200e", "mixed", data=data)
    k = key_line_index(raw, "work_status")
    old_ending = ending_of(split_lines(raw)[k])
    assert old_ending == (b"\r\n" if k % 2 == 0 else b"\n")
    _, answer = set_field(tmp_path, "ACS-200e", "work_status", "in_progress")
    assert answer["outcome"] == "landed", answer
    new = split_lines(path.read_bytes())[k]
    assert new == b"work_status: in_progress" + old_ending


@pytest.mark.parametrize("name", ["lf", "crlf"])
@pytest.mark.parametrize("final_ending", [True, False])
def test_final_line_ending_presence_is_preserved(tmp_path, name, final_ending):
    # covers: ACS-1800a-4
    # angle: boundary
    """AC-4: the result ends with a line ending exactly when the original did."""
    base = frozen("ACS-200e")
    data = base if final_ending else base.rstrip(b"\n")
    path, raw = one_record(tmp_path, "ACS-200e", name, data=data)
    assert raw.endswith((b"\n")) is final_ending
    _, answer = set_field(tmp_path, "ACS-200e", "work_status", "in_progress")
    assert answer["outcome"] == "landed", answer
    assert path.read_bytes().endswith(b"\n") is final_ending


@pytest.mark.parametrize("name", ["lf", "crlf"])
def test_comments_key_order_and_quoted_values_of_acs_100a_6_are_byte_identical(tmp_path, name):
    # covers: ACS-1800a-4
    # angle: real_artifact
    """AC-4: on frozen ACS-100a-6 every line other than work_status is byte-equal, in the same order."""
    path, raw = one_record(tmp_path, "ACS-100a-6", name)
    before = split_lines(raw)
    assert sum(1 for ln in before if ln.startswith(b"#")) == 3, "fixture must carry the column-0 comments"
    k = key_line_index(raw, "work_status")
    _, answer = set_field(tmp_path, "ACS-100a-6", "work_status", "in_progress")
    assert answer["outcome"] == "landed", answer
    after = split_lines(path.read_bytes())
    assert len(after) == len(before)
    assert [ln for i, ln in enumerate(after) if i != k] == [ln for i, ln in enumerate(before) if i != k]
    assert after[k] == b"work_status: in_progress" + ending_of(before[k])


def test_ki_bo_003_and_ki_bo_022_regression_files_run_against_the_writer(tmp_path):
    # covers: ACS-1800a-4
    # angle: criterion
    """AC-4: the KI-BO-003 and KI-BO-022 regression files, pointed at the writer, pass in full."""
    assert_parity("test_ki_bo_003_ac_yaml_preservation", tmp_path)
    assert_parity("test_bo2400e_4_crlf_preservation", tmp_path)


def test_cli_set_field_on_a_mixed_ending_record_is_reachable(tmp_path):
    # covers: ACS-1800a-4
    # angle: reachability
    """AC-4: the real command on the mixed variant answers landed with exit status 0."""
    one_record(tmp_path, "ACS-200e", "mixed")
    proc, answer = set_field(tmp_path, "ACS-200e", "work_status", "in_progress")
    assert proc.returncode == 0, proc.stderr
    assert answer["outcome"] == "landed", answer
