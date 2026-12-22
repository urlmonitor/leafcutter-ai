"""
MODULE: unit_tests/ac_store/test_acs_1800a_3_i.py
GOAL: Red tests for ACS-1800a-3-i - adding one item to a list is idempotent and keeps
    the list's own layout (column-0 block list, one-line flow list, empty flow list).

Fixtures: frozen real records ACS-200e (implemented_by block list at column 0,
covered_by []) and ACS-1800 (covered_by one-line flow list of seven ids), LF and CRLF.
The KI-ACS-20260925 regression through add_item lives in
test_ki_acs_20260925_fix_ac_orphans_flush_left_lists.py (a new file, ACS-1800a-3-i).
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

NAMES = ["lf", "crlf"]
OLD_IMPL = [
    "scripts/ac_store/validate_ac_schema.py",
    "unit_tests/ac_store/test_acs_200e_validator_schema_parity.py",
]


def _added(tmp_path: Path, name: str, ac_id: str, field: str, item):
    path, raw = one_record(tmp_path, ac_id, name)
    proc, answer = add_item(tmp_path, ac_id, field, item)
    assert proc.returncode == 0, proc.stderr
    assert answer["outcome"] == "landed", answer
    return path, raw, path.read_bytes()


def _without_key_lines(data: bytes, key: str) -> list[bytes]:
    """All lines except the key line and its contiguous list-item lines."""
    lines = split_lines(data)
    k = key_line_index(data, key)
    drop = {k}
    i = k + 1
    while i < len(lines) and (lines[i].startswith(b"- ") or lines[i].startswith(b"  - ")):
        drop.add(i)
        i += 1
    return [ln for i, ln in enumerate(lines) if i not in drop]


@pytest.mark.parametrize("name", NAMES)
def test_cli_add_item_appends_after_the_two_old_implemented_by_items(tmp_path, name):
    # covers: ACS-1800a-3-i
    # angle: reachability
    """AC-3-i: the two old items followed by scripts/c.py."""
    _, _, after = _added(tmp_path, name, "ACS-200e", "implemented_by", "scripts/c.py")
    assert load(after)["implemented_by"] == [*OLD_IMPL, "scripts/c.py"]


@pytest.mark.parametrize("name", NAMES)
def test_appended_item_dash_sits_at_column_zero_like_its_siblings(tmp_path, name):
    # covers: ACS-1800a-3-i
    # angle: real_artifact
    """AC-3-i: the new item line starts with '- ' at column 0."""
    _, _, after = _added(tmp_path, name, "ACS-200e", "implemented_by", "scripts/c.py")
    lines = split_lines(after)
    k = key_line_index(after, "implemented_by")
    assert lines[k + 3].rstrip(b"\r\n") == b"- scripts/c.py"
    assert lines[k + 1].startswith(b"- ") and lines[k + 2].startswith(b"- ")


@pytest.mark.parametrize("name", NAMES)
def test_bytes_outside_the_implemented_by_lines_are_unchanged_by_add_item(tmp_path, name):
    # covers: ACS-1800a-3-i
    # angle: criterion
    """AC-3-i: with the implemented_by lines removed, original and result are byte-equal."""
    _, raw, after = _added(tmp_path, name, "ACS-200e", "implemented_by", "scripts/c.py")
    assert _without_key_lines(after, "implemented_by") == _without_key_lines(raw, "implemented_by")


@pytest.mark.parametrize("name", NAMES)
def test_second_add_of_the_same_item_answers_already_set(tmp_path, name):
    # covers: ACS-1800a-3-i
    # angle: criterion
    """AC-3-i: the second add answers already_set with exit status 0."""
    _added(tmp_path, name, "ACS-200e", "implemented_by", "scripts/c.py")
    proc, answer = add_item(tmp_path, "ACS-200e", "implemented_by", "scripts/c.py")
    assert answer["outcome"] == "already_set", answer
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize("name", NAMES)
def test_already_set_add_item_leaves_the_file_byte_identical_to_after_the_first_add(tmp_path, name):
    # covers: ACS-1800a-3-i
    # angle: discrimination
    """AC-3-i: bytes after the second add equal the bytes after the first.

    Wrong versions caught: append the item again without checking for an equal
    item (the list would hold it twice); answer already_set after rewriting the file.
    """
    path, _, after_first = _added(tmp_path, name, "ACS-200e", "implemented_by", "scripts/c.py")
    _, answer = add_item(tmp_path, "ACS-200e", "implemented_by", "scripts/c.py")
    assert answer["outcome"] == "already_set", answer
    assert path.read_bytes() == after_first
    assert load(path.read_bytes())["implemented_by"].count("scripts/c.py") == 1


@pytest.mark.parametrize("name", NAMES)
def test_flow_list_covered_by_on_acs_1800_gains_acs_1800h(tmp_path, name):
    # covers: ACS-1800a-3-i
    # angle: criterion
    """AC-3-i: the seven ids followed by ACS-1800h."""
    _, raw, after = _added(tmp_path, name, "ACS-1800", "covered_by", "ACS-1800h")
    seven = load(raw)["covered_by"]
    assert len(seven) == 7
    assert load(after)["covered_by"] == [*seven, "ACS-1800h"]


@pytest.mark.parametrize("name", NAMES)
def test_covered_by_stays_a_one_line_flow_list(tmp_path, name):
    # covers: ACS-1800a-3-i
    # angle: discrimination
    """AC-3-i: the covered_by key line is one line ending in ']' and no '- ' line follows it.

    Wrong version caught: convert the flow list into a block list.
    """
    _, _, after = _added(tmp_path, name, "ACS-1800", "covered_by", "ACS-1800h")
    lines = split_lines(after)
    k = key_line_index(after, "covered_by")
    line = lines[k].rstrip(b"\r\n")
    assert line.startswith(b"covered_by") and line.endswith(b"]") and b"ACS-1800h" in line
    assert not lines[k + 1].startswith((b"- ", b"  - "))


@pytest.mark.parametrize("name", NAMES)
def test_every_other_line_of_acs_1800_is_byte_identical(tmp_path, name):
    # covers: ACS-1800a-3-i
    # angle: criterion
    """AC-3-i: every line except covered_by is byte-identical (also for the empty flow list on ACS-200e)."""
    _, raw, after = _added(tmp_path, name, "ACS-1800", "covered_by", "ACS-1800h")
    assert _without_key_lines(after, "covered_by") == _without_key_lines(raw, "covered_by")
    path2, raw2 = one_record(tmp_path / "empty", "ACS-200e", name)
    _, answer = add_item(tmp_path / "empty", "ACS-200e", "covered_by", "ACS-200e-1")
    assert answer["outcome"] == "landed", answer
    assert _without_key_lines(path2.read_bytes(), "covered_by") == _without_key_lines(raw2, "covered_by")


@pytest.mark.parametrize("name", NAMES)
def test_empty_flow_list_covered_by_takes_one_item(tmp_path, name):
    # covers: ACS-1800a-3-i
    # angle: boundary
    """AC-3-i: covered_by [] becomes ["ACS-200e-1"] and stays a one-line flow list."""
    _, _, after = _added(tmp_path, name, "ACS-200e", "covered_by", "ACS-200e-1")
    assert load(after)["covered_by"] == ["ACS-200e-1"]
    lines = split_lines(after)
    k = key_line_index(after, "covered_by")
    assert lines[k].rstrip(b"\r\n").endswith(b"]")
    assert not lines[k + 1].startswith((b"- ", b"  - "))


def test_add_item_on_a_scalar_field_is_refused_as_not_a_list(tmp_path):
    # covers: ACS-1800a-3-i
    # angle: failure
    """AC-3-i: add-item on work_status is refused_not_a_list naming work_status."""
    one_record(tmp_path, "ACS-200e", "lf")
    _, answer = add_item(tmp_path, "ACS-200e", "work_status", "in_progress")
    assert answer["outcome"] == "refused_not_a_list", answer
    assert "work_status" in answer["reason"]


@pytest.mark.parametrize("name", NAMES)
def test_not_a_list_refusal_leaves_the_file_byte_identical(tmp_path, name):
    # covers: ACS-1800a-3-i
    # angle: criterion
    """AC-3-i: the refused add-item leaves the bytes untouched."""
    path, raw = one_record(tmp_path, "ACS-200e", name)
    _, answer = add_item(tmp_path, "ACS-200e", "work_status", "in_progress")
    assert answer["outcome"] == "refused_not_a_list", answer
    assert path.read_bytes() == raw
