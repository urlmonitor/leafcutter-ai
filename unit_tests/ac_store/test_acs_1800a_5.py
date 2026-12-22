"""
MODULE: unit_tests/ac_store/test_acs_1800a_5.py
GOAL: Red tests for ACS-1800a-5 - a multi-line value is stored so it reads back
    exactly as given, or it is refused (KI-ACS-017: a blank line inside a scalar
    truncated the matched region and corrupted the record).

Fixture: frozen real record GE-123a-4 (multi-line amended_by entries with blank
lines inside a scalar), LF and CRLF.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_parity import assert_parity  # noqa: E402
from _ac_record_support import (  # noqa: E402
    SCRIPTS_AC_STORE,
    load,
    one_record,
    set_field,
    snapshot,
)

NAMES = ["lf", "crlf"]
NOTES_VALUE = (
    "First paragraph of the notes.\n"
    "\n"
    "  Second paragraph starts with two spaces and holds key: value # not a comment\n"
    "\n"
    "Third paragraph without a final newline"
)
SURROGATE = "bad \ud800 value"


@pytest.mark.parametrize("name", NAMES)
def test_cli_notes_value_reads_back_character_for_character_on_ge_123a_4(tmp_path, name):
    # covers: ACS-1800a-5
    # angle: reachability
    """AC-5: loading afterwards gives notes equal to the given value, character for character."""
    path, _ = one_record(tmp_path, "GE-123a-4", name)
    proc, answer = set_field(tmp_path, "GE-123a-4", "notes", NOTES_VALUE)
    assert proc.returncode == 0, proc.stderr
    assert answer["outcome"] == "landed", answer
    assert load(path.read_bytes())["notes"] == NOTES_VALUE


@pytest.mark.parametrize("name", NAMES)
def test_amended_by_loads_equal_after_a_notes_write(tmp_path, name):
    # covers: ACS-1800a-5
    # angle: discrimination
    """AC-5: amended_by loaded before equals loaded after (blank lines inside its scalars).

    Wrong versions caught: revert the fix; end the field at the first blank line
    instead of the next parsed top-level key.
    """
    path, raw = one_record(tmp_path, "GE-123a-4", name)
    before = load(raw)["amended_by"]
    assert len(before) >= 1
    _, answer = set_field(tmp_path, "GE-123a-4", "notes", NOTES_VALUE)
    assert answer["outcome"] == "landed", answer
    assert load(path.read_bytes())["amended_by"] == before


@pytest.mark.parametrize("name", NAMES)
def test_unpaired_surrogate_value_is_refused_as_not_storable(tmp_path, monkeypatch, name):
    # covers: ACS-1800a-5
    # angle: failure
    """AC-5: a lone surrogate is refused_value_not_storable by the command and by the module; no temp file appears."""
    path, raw = one_record(tmp_path, "GE-123a-4", name)
    listing = snapshot(tmp_path)
    proc, answer = set_field(tmp_path, "GE-123a-4", "notes", SURROGATE)
    assert answer["outcome"] == "refused_value_not_storable", answer
    assert "Traceback" not in proc.stderr
    assert sorted(snapshot(tmp_path)) == sorted(listing)

    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(SCRIPTS_AC_STORE))
    import ac_record

    in_process = ac_record.set_field("GE-123a-4", "notes", SURROGATE)
    assert in_process["outcome"] == "refused_value_not_storable", in_process
    assert sorted(snapshot(tmp_path)) == sorted(listing)
    assert path.read_bytes() == raw


@pytest.mark.parametrize("name", NAMES)
def test_surrogate_refusal_leaves_ge_123a_4_byte_identical(tmp_path, name):
    # covers: ACS-1800a-5
    # angle: criterion
    """AC-5: the refused request leaves the record byte-identical."""
    path, raw = one_record(tmp_path, "GE-123a-4", name)
    _, answer = set_field(tmp_path, "GE-123a-4", "notes", SURROGATE)
    assert answer["outcome"] == "refused_value_not_storable", answer
    assert path.read_bytes() == raw


def test_ki_acs_017_regression_file_runs_against_the_writer(tmp_path):
    # covers: ACS-1800a-5
    # angle: criterion
    """AC-5: test_acd_1200b_5_ii.py, pointed at the writer, passes in full."""
    assert_parity("test_acd_1200b_5_ii", tmp_path)
