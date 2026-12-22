"""
MODULE: unit_tests/ac_store/test_acs_1800a_3.py
GOAL: Red tests for ACS-1800a-3 - a list value is replaced whole, whether its
    dashes sit at column 0 (ACS-200e implemented_by, as yaml.safe_dump writes them)
    or are indented two spaces (ACS-1700e-3-i components).

Guards KI-ACS-20260925-fix-ac-orphans-flush-left-lists.  Fixtures are the frozen real
records, LF and CRLF.  Note: ACS-200e's notes prose quotes the first old path, so
"the old item is gone" is asserted on list-item lines, not on a raw substring.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_support import key_line_index, load, one_record, set_field, split_lines  # noqa: E402

NAMES = ["lf", "crlf"]
NEW_IMPL = ["scripts/a.py", "scripts/b.py"]
OLD_IMPL = [
    "scripts/ac_store/validate_ac_schema.py",
    "unit_tests/ac_store/test_acs_200e_validator_schema_parity.py",
]
NEW_COMP = ["ac_store", "build_orchestration"]


def _items(lines: list[bytes], key_idx: int) -> list[int]:
    """Indices of the contiguous list-item lines directly after the key line."""
    out = []
    i = key_idx + 1
    while i < len(lines) and (lines[i].startswith(b"- ") or lines[i].startswith(b"  - ")):
        out.append(i)
        i += 1
    return out


def _replaced(tmp_path: Path, name: str, ac_id: str, field: str, value):
    path, raw = one_record(tmp_path, ac_id, name)
    proc, answer = set_field(tmp_path, ac_id, field, value)
    assert proc.returncode == 0, proc.stderr
    assert answer["outcome"] == "landed", answer
    return path, raw, path.read_bytes()


@pytest.mark.parametrize("name", NAMES)
def test_cli_replaces_implemented_by_with_exactly_the_two_new_items_in_order(tmp_path, name):
    # covers: ACS-1800a-3
    # angle: reachability
    """AC-3: implemented_by loads as exactly the two new items, in order."""
    _, _, after = _replaced(tmp_path, name, "ACS-200e", "implemented_by", NEW_IMPL)
    assert load(after)["implemented_by"] == NEW_IMPL


@pytest.mark.parametrize("name", NAMES)
def test_neither_old_implemented_by_item_remains_anywhere_in_the_file(tmp_path, name):
    # covers: ACS-1800a-3
    # angle: discrimination
    """AC-3: no old item survives as a list line anywhere (KI-ACS-20260925 orphaned column-0 items).

    Wrong versions caught: revert the fix; end the list at the first column-0 dash;
    require an indented dash to recognise an item.
    """
    path, raw = one_record(tmp_path, "ACS-200e", name)
    before_lines = [ln.rstrip(b"\r\n") for ln in split_lines(raw)]
    for old in OLD_IMPL:
        assert b"- " + old.encode() in before_lines, "fixture must hold the old items at column 0"
    _, answer = set_field(tmp_path, "ACS-200e", "implemented_by", NEW_IMPL)
    assert answer["outcome"] == "landed", answer
    after_lines = [ln.rstrip(b"\r\n") for ln in split_lines(path.read_bytes())]
    for old in OLD_IMPL:
        assert not any(ln.strip() == b"- " + old.encode() for ln in after_lines), old
    assert load(path.read_bytes())["implemented_by"] == NEW_IMPL


@pytest.mark.parametrize("name", NAMES)
def test_new_implemented_by_dashes_sit_at_column_zero(tmp_path, name):
    # covers: ACS-1800a-3
    # angle: real_artifact
    """AC-3: every new item line begins with '- ' at column 0."""
    _, _, after = _replaced(tmp_path, name, "ACS-200e", "implemented_by", NEW_IMPL)
    lines = split_lines(after)
    items = _items(lines, key_line_index(after, "implemented_by"))
    assert len(items) == 2
    assert all(lines[i].startswith(b"- ") for i in items)


@pytest.mark.parametrize("name", NAMES)
def test_bytes_from_the_next_top_level_key_to_end_of_file_are_unchanged(tmp_path, name):
    # covers: ACS-1800a-3
    # angle: criterion
    """AC-3: from the next top-level key (change_target) to EOF the bytes are equal."""
    _, raw, after = _replaced(tmp_path, name, "ACS-200e", "implemented_by", NEW_IMPL)
    b_idx, a_idx = key_line_index(raw, "change_target"), key_line_index(after, "change_target")
    assert b"".join(split_lines(after)[a_idx:]) == b"".join(split_lines(raw)[b_idx:])


@pytest.mark.parametrize("name", NAMES)
def test_indented_components_list_on_acs_1700e_3_i_is_replaced_whole(tmp_path, name):
    # covers: ACS-1800a-3
    # angle: criterion
    """AC-3: components on the frozen indented record loads as exactly the two new items."""
    _, _, after = _replaced(tmp_path, name, "ACS-1700e-3-i", "components", NEW_COMP)
    assert load(after)["components"] == NEW_COMP


@pytest.mark.parametrize("name", NAMES)
def test_new_components_items_keep_the_two_space_indent(tmp_path, name):
    # covers: ACS-1800a-3
    # angle: discrimination
    """AC-3: new component items begin with exactly two spaces then a dash.

    Wrong versions caught: always emit column-0 dashes; always emit indented dashes
    (the column-0 case is the implemented_by test above).
    """
    _, raw, after = _replaced(tmp_path, name, "ACS-1700e-3-i", "components", NEW_COMP)
    lines = split_lines(after)
    items = _items(lines, key_line_index(after, "components"))
    assert len(items) == 2
    assert all(lines[i].startswith(b"  - ") and not lines[i].startswith(b"   ") for i in items)

    # The other half of "keeps the layout it replaces": a column-0 list stays column 0.
    # An implementation that always indents the dashes keeps this record's components
    # list right (it is indented already) and only shows on a column-0 list.
    _, _, after0 = _replaced(tmp_path / "column_zero", name, "ACS-200e", "implemented_by", NEW_IMPL)
    lines0 = split_lines(after0)
    items0 = _items(lines0, key_line_index(after0, "implemented_by"))
    assert len(items0) == 2
    assert all(lines0[i].startswith(b"- ") for i in items0)


@pytest.mark.parametrize("name", NAMES)
def test_bytes_outside_the_components_lines_are_unchanged(tmp_path, name):
    # covers: ACS-1800a-3
    # angle: criterion
    """AC-3: removing the components lines from original and result leaves equal bytes."""
    _, raw, after = _replaced(tmp_path, name, "ACS-1700e-3-i", "components", NEW_COMP)

    def without(data: bytes) -> bytes:
        lines = split_lines(data)
        k = key_line_index(data, "components")
        drop = {k, *_items(lines, k)}
        return b"".join(ln for i, ln in enumerate(lines) if i not in drop)

    assert without(after) == without(raw)
