"""
MODULE: unit_tests/ac_store/test_ki_acs_20260925_fix_ac_orphans_flush_left_lists.py
GOAL: Regression test for KI-ACS-20260925-fix-ac-orphans-flush-left-lists, driven
    through the AC-record writer's add_item (ACS-1800a-3-i).  ACS-1800g-3 reuses it
    for the orphan fixer.

Fixture: the frozen byte copy of the real parent ACD-1200a-11, whose covered_by list
has its dashes at column 0 (as yaml.safe_dump writes them).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_support import (  # noqa: E402
    add_item,
    key_line_index,
    load,
    one_record,
    split_lines,
)

CHILD = "ACD-1200a-11-ii"


@pytest.mark.parametrize("name", ["lf", "crlf"])
def test_ki_acs_20260925_fix_ac_orphans_flush_left_lists_regression_through_add_item(tmp_path, name):
    # covers: ACS-1800a-3-i
    # angle: discrimination
    """AC-3-i: the parent still loads and the child id follows the existing items at column 0.

    Wrong versions caught: revert the fix; indent the new child under column-0 dashes.
    """
    path, raw = one_record(tmp_path, "ACD-1200a-11", name)
    before = load(raw)["covered_by"]
    proc, answer = add_item(tmp_path, "ACD-1200a-11", "covered_by", CHILD)
    assert proc.returncode == 0, proc.stderr
    assert answer["outcome"] == "landed", answer
    after = path.read_bytes()
    assert load(after)["covered_by"] == [*before, CHILD]
    lines = split_lines(after)
    k = key_line_index(after, "covered_by")
    position = k + 1 + len(before)
    assert lines[position].rstrip(b"\r\n") == b"- " + CHILD.encode()
    assert all(lines[k + 1 + i].startswith(b"- ") for i in range(len(before)))
