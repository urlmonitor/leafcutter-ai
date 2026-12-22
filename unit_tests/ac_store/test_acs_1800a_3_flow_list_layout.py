"""
MODULE: unit_tests/ac_store/test_acs_1800a_3_flow_list_layout.py
GOAL: Red tests for ACS-1800a-3 it_requirements: "a replaced value keeps the layout of the
    value it replaces ... a one-line flow list stays a one-line flow list.  Only a key with
    no previous layout (an inserted key, or an empty value) takes the layout yaml.safe_dump
    would write."  Replacing a flow-list value currently comes out as a block list.

Fixtures: the frozen real records ACS-1800 (``covered_by: [ACS-1800a, ...]``, one line)
and ACS-200e (``covered_by: []``), LF and CRLF.

Note on the empty list: ``covered_by: []`` is an EMPTY value, which the same requirement
says takes the safe_dump layout (a block list); the test asserts that wording, not a flow
list.  It is a control row for the flow-list test (its layout differs on purpose).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_support import ending_of, key_line_index, load, one_record, set_field, split_lines  # noqa: E402

NAMES = ["lf", "crlf"]
NEW_ITEMS = ["c", "d"]


@pytest.mark.parametrize("name", NAMES)
def test_flow_list_value_stays_a_one_line_flow_list(tmp_path, name):
    # covers: ACS-1800a-3
    # angle: discrimination
    """AC-3: replacing ACS-1800's one-line flow covered_by keeps one flow-list line; no other line changes.

    Wrong version caught: render every replaced list as a block list (safe_dump layout).
    """
    path, raw = one_record(tmp_path, "ACS-1800", name)
    before = split_lines(raw)
    idx = key_line_index(raw, "covered_by")
    assert re.match(rb"covered_by: \[.*\]\r?\n$", before[idx]), "fixture must hold a one-line flow list"

    _, answer = set_field(tmp_path, "ACS-1800", "covered_by", NEW_ITEMS)

    assert answer["outcome"] == "landed", answer
    after_bytes = path.read_bytes()
    assert load(after_bytes)["covered_by"] == NEW_ITEMS
    after = split_lines(after_bytes)
    assert len(after) == len(before), "a one-line flow list is replaced by one line"
    assert re.fullmatch(rb"covered_by: \[\s*c\s*,\s*d\s*\]" + ending_of(before[idx]), after[idx]), after[idx]
    assert after[:idx] == before[:idx] and after[idx + 1:] == before[idx + 1:]


@pytest.mark.parametrize("name", NAMES)
def test_empty_list_value_takes_the_safe_dump_layout_and_nothing_else_changes(tmp_path, name):
    # covers: ACS-1800a-3
    # angle: boundary
    """AC-3: an empty ``covered_by: []`` has no layout to keep; the new items load back equal and only that field's lines change."""
    path, raw = one_record(tmp_path, "ACS-200e", name)
    before = split_lines(raw)
    idx = key_line_index(raw, "covered_by")
    assert before[idx].rstrip(b"\r\n") == b"covered_by: []"

    _, answer = set_field(tmp_path, "ACS-200e", "covered_by", NEW_ITEMS)

    assert answer["outcome"] == "landed", answer
    after_bytes = path.read_bytes()
    assert load(after_bytes)["covered_by"] == NEW_ITEMS
    after = split_lines(after_bytes)
    assert after[:idx] == before[:idx]
    assert after[len(after) - (len(before) - idx - 1):] == before[idx + 1:]
