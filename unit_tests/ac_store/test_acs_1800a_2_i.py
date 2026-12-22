"""
MODULE: unit_tests/ac_store/test_acs_1800a_2_i.py
GOAL: Red tests for ACS-1800a-2-i - a valid record whose multi-line value only
    looks like a second key (KI-BO-023 counterexamples) is changed, not refused.

Fixtures are byte edits of the frozen real records ACS-200e (one continuation line of
its double-quoted notes moved to column 0 and reading "work_status: todo when the run
fails") and BO-202 (U+2028 inserted into its double-quoted title value), in LF and CRLF.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_support import (  # noqa: E402
    ending_of,
    frozen,
    load,
    one_record,
    set_field,
    split_lines,
)
from _ac_record_1800d_support import (  # noqa: E402
    answer_of,
    evidence_args,
    install_key,
    make_grant,
    seam_run,
    set_args,
)

NAMES = ["lf", "crlf"]
MOVED = b"work_status: todo when the run fails"
U2028 = b"\xe2\x80\xa8"  # U+2028 LINE SEPARATOR as UTF-8 bytes


def _column_zero_record(tmp_path: Path, name: str):
    lines = frozen("ACS-200e").split(b"\n")
    idx = [i for i, ln in enumerate(lines) if ln.startswith(b"  REOPENED 2026-08-25")][0]
    lines[idx] = MOVED
    path, raw = one_record(tmp_path, "ACS-200e", name, data=b"\n".join(lines))
    assert load(raw)["work_status"] == "todo", "fixture must still load with exactly one work_status key"
    return path, raw, idx


def _u2028_record(tmp_path: Path, name: str):
    """BO-202 with U+2028 inside the double-quoted title value (line 6 of the frozen bytes).

    PyYAML ends a block scalar at U+2028, so the character cannot sit in the criteria
    block; inside a quoted scalar the record still loads (ACS-1800a-2-i, amended 2026-12-22).
    """
    lines = frozen("BO-202").split(b"\n")
    idx = [i for i, ln in enumerate(lines) if ln.startswith(b'title: "')][0]
    assert idx == 5, idx
    lines[idx] = lines[idx].replace(b"Auto-fix", b"Auto-" + U2028 + b"fix", 1)
    assert U2028 in lines[idx] and lines[idx].endswith(b'"')
    path, raw = one_record(tmp_path, "BO-202", name, data=b"\n".join(lines))
    assert load(raw)["id"] == "BO-202", "the starting copy must still load with yaml.safe_load"
    return path, raw, idx


@pytest.mark.parametrize("name", NAMES)
def test_cli_lands_on_a_record_whose_notes_continuation_line_sits_at_column_zero(tmp_path, name):
    # covers: ACS-1800a-2-i
    # angle: reachability
    """AC-2-i: outcome is landed, not refused_duplicate_key (KI-BO-023 counterexample).

    Wrong versions caught: revert the fix; count column-0 work_status lines instead
    of reading the parsed top-level keys.
    """
    _column_zero_record(tmp_path, name)
    proc, answer = set_field(tmp_path, "ACS-200e", "work_status", "in_progress")
    assert proc.returncode == 0, proc.stderr
    assert answer["outcome"] == "landed", answer
    assert answer["outcome"] != "refused_duplicate_key"


@pytest.mark.parametrize("name", NAMES)
def test_real_key_changes_not_the_column_zero_continuation_line(tmp_path, name):
    # covers: ACS-1800a-2-i
    # angle: discrimination
    """AC-2-i: the loaded work_status is in_progress and the moved continuation line is byte-identical.

    Wrong version caught: edit the column-0 continuation line instead of the real key.
    """
    path, raw, idx = _column_zero_record(tmp_path, name)
    _, answer = set_field(tmp_path, "ACS-200e", "work_status", "in_progress")
    assert answer["outcome"] == "landed", answer
    after = path.read_bytes()
    assert load(after)["work_status"] == "in_progress"
    assert split_lines(after)[idx] == MOVED + ending_of(split_lines(raw)[idx])


@pytest.mark.parametrize("name", NAMES)
def test_notes_value_loads_equal_after_the_change(tmp_path, name):
    # covers: ACS-1800a-2-i
    # angle: real_artifact
    """AC-2-i: the notes value loaded from disk afterwards equals the value loaded before."""
    path, raw, _ = _column_zero_record(tmp_path, name)
    before = load(raw)["notes"]
    _, answer = set_field(tmp_path, "ACS-200e", "work_status", "in_progress")
    assert answer["outcome"] == "landed", answer
    assert load(path.read_bytes())["notes"] == before


@pytest.mark.parametrize("name", NAMES)
def test_record_with_u2028_in_title_is_changed_not_refused(tmp_path, name):
    # covers: ACS-1800a-2-i
    # angle: criterion
    """AC-2-i: a record holding U+2028 inside its double-quoted title is changed (landed)."""
    path, _, _ = _u2028_record(tmp_path, name)
    _, answer = set_field(tmp_path, "BO-202", "work_status", "in_progress")
    assert answer["outcome"] == "landed", answer
    assert load(path.read_bytes())["work_status"] == "in_progress"


@pytest.mark.parametrize("name", NAMES)
def test_line_holding_u2028_is_byte_identical_after_the_change(tmp_path, name):
    # covers: ACS-1800a-2-i
    # angle: discrimination
    """AC-2-i: split only at LF/CRLF; the U+2028 line and every later line are unchanged.

    Wrong version caught: split file lines on the parser's line-break set
    (U+0085, U+2028, U+2029) instead of LF and CRLF.
    """
    path, raw, idx = _u2028_record(tmp_path, name)
    _, answer = set_field(tmp_path, "BO-202", "work_status", "in_progress")
    assert answer["outcome"] == "landed", answer
    before, after = split_lines(raw), split_lines(path.read_bytes())
    assert len(before) == len(after)
    assert U2028 in after[idx] and after[idx] == before[idx]
    changed = [i for i in range(len(before)) if before[i] != after[i]]
    assert len(changed) == 1 and changed[0] > idx, changed
    assert after[changed[0] + 1:] == before[changed[0] + 1:]

    # The same split also decides which line endings a replaced field keeps: replace the
    # field that HOLDS the U+2028 (title) in a record whose lines end differently (mixed
    # endings; the title line ends LF while the first line ends CRLF).  Splitting the
    # replaced lines at U+2028 gives an extra piece with no ending and the new line then
    # takes the file's first ending instead of its own.
    mixed_dir = tmp_path / "mixed_endings"
    path2, raw2, idx2 = _u2028_record(mixed_dir, "mixed")
    before2 = split_lines(raw2)
    assert ending_of(before2[idx2]) != ending_of(before2[0]), "fixture: title line ends unlike the first line"
    # ACS-1800d: a title change is a protected change, so it carries a signed requirement-defining
    # grant (the field stays title: it is the field that holds the U+2028 line).
    key, specs = install_key(mixed_dir)
    grant = make_grant(key, load(raw2), kind="requirement_defining", record_id="BO-202", field="title",
                       role="product-owner", channel="graph_stage")
    proc2 = seam_run(mixed_dir, specs, *set_args("BO-202", "title", "A title without the separator",
                                                  *evidence_args(grant)))
    answer2 = answer_of(proc2)
    assert answer2["outcome"] == "landed", answer2
    after2 = split_lines(path2.read_bytes())
    assert len(after2) == len(before2)
    assert [i for i in range(len(before2)) if before2[i] != after2[i]] == [idx2]
    assert ending_of(after2[idx2]) == ending_of(before2[idx2])
