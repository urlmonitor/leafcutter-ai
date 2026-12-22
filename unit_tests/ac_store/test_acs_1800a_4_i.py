"""
MODULE: unit_tests/ac_store/test_acs_1800a_4_i.py
GOAL: Red tests for ACS-1800a-4-i - a replaced multi-line value takes the line
    endings of the lines it replaces (n-th produced line takes the n-th replaced
    line's ending; extra lines take the last replaced line's ending).

Fixture: frozen real ACS-200e whose notes is the LAST key (a quoted string over
many lines with blank lines), as CRLF and as the mixed variant.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_support import ending_of, key_line_index, one_record, set_field, split_lines  # noqa: E402

TWENTY = "\n".join(f"replacement line {n}" for n in range(1, 21))
THREE_WITH_BLANK = "first line\nsecond line\n\nthird line"


def test_cli_multi_line_notes_in_a_crlf_record_has_no_bare_lf_in_its_lines(tmp_path):
    # covers: ACS-1800a-4-i
    # angle: reachability
    """AC-4-i: every line produced for notes in a CRLF record ends with CRLF."""
    path, raw = one_record(tmp_path, "ACS-200e", "crlf")
    k = key_line_index(raw, "notes")
    proc, answer = set_field(tmp_path, "ACS-200e", "notes", TWENTY)
    assert proc.returncode == 0, proc.stderr
    assert answer["outcome"] == "landed", answer
    produced = split_lines(path.read_bytes())[k:]
    assert len(produced) >= 20
    assert all(ending_of(line) == b"\r\n" for line in produced), produced


def test_crlf_file_contains_no_bare_lf_byte_afterwards(tmp_path):
    # covers: ACS-1800a-4-i
    # angle: discrimination
    """AC-4-i: a whole-file scan finds no LF that is not preceded by CR.

    Wrong versions caught: revert the fix; keep the LF the YAML emitter writes
    inside a multi-line value.
    """
    path, _ = one_record(tmp_path, "ACS-200e", "crlf")
    _, answer = set_field(tmp_path, "ACS-200e", "notes", TWENTY)
    assert answer["outcome"] == "landed", answer
    assert re.search(rb"(?<!\r)\n", path.read_bytes()) is None


def test_nth_produced_line_takes_the_ending_of_the_nth_replaced_line_in_the_mixed_variant(tmp_path):
    # covers: ACS-1800a-4-i
    # angle: criterion
    """AC-4-i: produced line n ends like replaced line n; extra lines take the last replaced line's ending."""
    path, raw = one_record(tmp_path, "ACS-200e", "mixed")
    k = key_line_index(raw, "notes")
    replaced = [ending_of(line) for line in split_lines(raw)[k:]]
    assert len(replaced) > 3 and {b"\r\n", b"\n"} <= set(replaced)
    _, answer = set_field(tmp_path, "ACS-200e", "notes", THREE_WITH_BLANK)
    assert answer["outcome"] == "landed", answer
    produced = [ending_of(line) for line in split_lines(path.read_bytes())[k:]]
    assert len(produced) >= 4
    for n, ending in enumerate(produced):
        assert ending == replaced[min(n, len(replaced) - 1)], f"produced line {n}"


def test_lines_outside_notes_keep_their_own_ending_in_the_mixed_variant(tmp_path):
    # covers: ACS-1800a-4-i
    # angle: real_artifact
    """AC-4-i: read back as bytes, every line outside notes still has its own ending."""
    path, raw = one_record(tmp_path, "ACS-200e", "mixed")
    k = key_line_index(raw, "notes")
    _, answer = set_field(tmp_path, "ACS-200e", "notes", THREE_WITH_BLANK)
    assert answer["outcome"] == "landed", answer
    assert split_lines(path.read_bytes())[:k] == split_lines(raw)[:k]
