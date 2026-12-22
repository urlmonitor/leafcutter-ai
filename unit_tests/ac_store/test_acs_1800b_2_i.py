"""
MODULE: unit_tests/ac_store/test_acs_1800b_2_i.py
GOAL: Red tests for ACS-1800b-2-i - an unrelated old schema fault does not block a
    change; an unreadable record is refused untouched.

Fixture: frozen real record ACS-200e (LF and CRLF); the legacy_note key is added
by byte insertion, the truncated record by cutting the real bytes.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800b_support import NAMES, listing, run_cli, set_args  # noqa: E402
from _ac_record_support import answer_of, frozen, make_store, split_lines, variant  # noqa: E402

REQUEST = set_args("ACS-200e", "work_status", "in_progress")


def _with_legacy_note(name: str) -> bytes:
    lines = split_lines(variant(frozen("ACS-200e"), name))
    eol = b"\r\n" if name == "crlf" else b"\n"
    return b"".join(lines[:1]) + b"legacy_note: kept as it is" + eol + b"".join(lines[1:])


def _cut_off(name: str) -> bytes:
    data = variant(frozen("ACS-200e"), name)
    at = data.index(b"criteria:") + len(b"criteria:")
    return data[:at] + b' |\n  Given a "cut off in the middle\n- [unterminated'


def _store(tmp_path, data: bytes) -> Path:
    return make_store(tmp_path, {"ACS-200e": data})["ACS-200e"]


@pytest.mark.parametrize("name", NAMES)
def test_cli_lands_on_a_record_carrying_a_key_the_schema_does_not_define(tmp_path, name):
    # covers: ACS-1800b-2-i
    # angle: reachability
    """AC-2-i: the change lands (exit 0) although legacy_note is not a schema property.

    Wrong version caught: judge the whole record against the schema instead of only the changed field.
    """
    _store(tmp_path, _with_legacy_note(name))
    proc = run_cli(tmp_path, *REQUEST)
    answer = answer_of(proc)
    assert answer["outcome"] == "landed", answer
    assert proc.returncode == 0


@pytest.mark.parametrize("name", NAMES)
def test_legacy_note_line_is_byte_identical_after_the_change(tmp_path, name):
    # covers: ACS-1800b-2-i
    # angle: real_artifact
    """AC-2-i: the legacy_note line is present and equal to before in the written bytes."""
    data = _with_legacy_note(name)
    path = _store(tmp_path, data)
    eol = b"\r\n" if name == "crlf" else b"\n"
    line = b"legacy_note: kept as it is" + eol
    assert answer_of(run_cli(tmp_path, *REQUEST))["outcome"] == "landed"
    after = path.read_bytes()
    assert after.count(line) == 1
    assert b"work_status: in_progress" in after


@pytest.mark.parametrize("name", NAMES)
def test_record_cut_off_mid_criteria_is_refused_as_unreadable(tmp_path, name):
    # covers: ACS-1800b-2-i
    # angle: failure
    """AC-2-i: refused_unreadable_record with the loader's position in the reason."""
    _store(tmp_path, _cut_off(name))
    proc = run_cli(tmp_path, *REQUEST)
    answer = answer_of(proc)
    assert answer["outcome"] == "refused_unreadable_record", answer
    assert "line" in answer["reason"].lower(), answer
    assert proc.returncode != 0


@pytest.mark.parametrize("name", NAMES)
def test_unreadable_record_refusal_leaves_the_file_byte_identical(tmp_path, name):
    # covers: ACS-1800b-2-i
    # angle: criterion
    """AC-2-i: bytes and directory listing are unchanged after the refusal."""
    data = _cut_off(name)
    path = _store(tmp_path, data)
    before = listing(path.parent)
    answer = answer_of(run_cli(tmp_path, *REQUEST))
    assert answer["outcome"] == "refused_unreadable_record", answer
    assert path.read_bytes() == data
    assert listing(path.parent) == before
