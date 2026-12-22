"""
MODULE: unit_tests/ac_store/test_acs_1800a_4_blank_after_block_scalar.py
GOAL: Red tests for ACS-1800a-4 ("comments, key order, quoting and blank lines outside the
    changed field's lines are copied as bytes"): replacing a block-scalar (``|``) field that
    is followed by a top-level blank line and/or a comment line must keep every later line
    byte for byte.  A reviewer found the blank line after the field is lost while the
    answer still says ``landed``.

Fixture: the frozen real record BO-202 (LF; CRLF derived by byte conversion).  No frozen
real record has a top-level blank line or comment right after a ``|`` field (scanned), so
the construction is added to a byte copy of the real record: the lines are inserted as
bytes directly after the ``notes: |`` block, before the next top-level key.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_support import frozen, load, one_record, set_field, split_lines  # noqa: E402

NAMES = ["lf", "crlf"]
COMMENT = b"# trailing comment that belongs to the next key"
TAILS = {
    "blank_line": [b""],
    "blank_line_and_comment": [b"", COMMENT],
    "comment_only": [COMMENT],
}
NEW_NOTES = "new\n"


def _with_tail(tail: list[bytes]) -> tuple[bytes, int, int]:
    """Frozen BO-202 (LF) with *tail* lines inserted right after its notes block.

    Returns (bytes, index of the notes key line, index of the first inserted line).
    """
    lines = frozen("BO-202").split(b"\n")
    start = lines.index(b"notes: |")
    end = start + 1
    while end < len(lines) and (lines[end] == b"" or lines[end].startswith(b" ")):
        end += 1
    while lines[end - 1] == b"":  # blank lines just before the next key are not the block's text
        end -= 1
    return b"\n".join(lines[:end] + tail + lines[end:]), start, end


@pytest.mark.parametrize("tail", sorted(TAILS))
@pytest.mark.parametrize("name", NAMES)
def test_lines_after_a_replaced_block_scalar_are_byte_identical(tmp_path, name, tail):
    # covers: ACS-1800a-4
    # angle: discrimination
    """AC-4: set_field on notes keeps the blank line / comment after the block scalar and every later line.

    Wrong versions caught: end the replaced region at the next key line instead of the
    parser's end of the block (swallows the blank line); strip trailing blank lines of
    the replaced region.
    """
    data, key_idx, insert_at = _with_tail(TAILS[tail])
    assert load(data)["id"] == "BO-202", "the constructed starting copy must still load"
    path, raw = one_record(tmp_path, "BO-202", name, data=data)
    before = split_lines(raw)

    _, answer = set_field(tmp_path, "BO-202", "notes", NEW_NOTES)

    assert answer["outcome"] == "landed", answer
    after_bytes = path.read_bytes()
    assert load(after_bytes)["notes"] == NEW_NOTES
    after = split_lines(after_bytes)
    assert after[:key_idx] == before[:key_idx], "every line above the changed field is unchanged"
    kept = len(before) - insert_at
    assert after[len(after) - kept:] == before[insert_at:], (
        "every line from the blank line / comment onward must be unchanged"
    )
