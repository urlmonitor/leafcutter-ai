"""
MODULE: unit_tests/ac_store/test_acs_1800c_review_gaps.py
GOAL: Red tests for three review findings on the AC record writer: a record that composes but fails on
    construction, a file named for the id that is empty or does not load, and a read-back that cannot
    be done after the swap.  Records are frozen byte copies of the real ACS-200e, LF and CRLF.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "ac_store"))

from _ac_record_1800b_support import set_args  # noqa: E402
from _ac_record_1800c_support import NAMES, make_repo, seam_run, strict_json  # noqa: E402
from _ac_record_support import frozen, run_cli, variant  # noqa: E402

REQUEST = ("work_status", "in_progress")
ID = "ACS-200e"
BAD_FILES = {"empty": b"", "garbage": b": : [\n"}


def _bad_date_record(name: str) -> bytes:
    raw = variant(frozen(ID), name)
    eol = b"\r\n" if name == "crlf" else b"\n"
    if not raw.endswith(b"\n"):
        raw += eol
    return raw + b"legacy_date: 2026-13-45" + eol


def _in_process(root: Path, monkeypatch):
    import ac_record  # noqa: PLC0415

    monkeypatch.chdir(root)
    return ac_record.set_field(ID, *REQUEST)


@pytest.mark.parametrize("name", NAMES)
def test_module_entry_answers_a_record_that_fails_on_construction(tmp_path, monkeypatch, name):
    # covers: ACS-1800c-2-i
    # angle: discrimination
    """AC-2-i: a record that composes but whose value does not construct (month 13) is answered
    refused_unreadable_record naming the cause; nothing is raised.

    Wrong version caught: only yaml.YAMLError is handled, so the ValueError of construction escapes.
    """
    path = make_repo(tmp_path, {ID: _bad_date_record(name)})[ID]
    before = path.read_bytes()
    answer = _in_process(tmp_path, monkeypatch)
    assert answer["outcome"] == "refused_unreadable_record", answer
    assert "month" in (answer.get("reason") or "").lower(), answer
    assert path.read_bytes() == before


@pytest.mark.parametrize("name", NAMES)
def test_command_answers_a_record_that_fails_on_construction_with_one_json_answer(tmp_path, name):
    # covers: ACS-1800c-2-i
    # angle: reachability
    """AC-2-i: the real command prints exactly one JSON answer and no traceback on either stream."""
    path = make_repo(tmp_path, {ID: _bad_date_record(name)})[ID]
    before = path.read_bytes()
    proc = run_cli(tmp_path, *set_args(ID, *REQUEST))
    assert "Traceback" not in proc.stdout and "Traceback" not in proc.stderr, proc.stderr[-500:]
    assert strict_json(proc.stdout)["outcome"] == "refused_unreadable_record", proc.stdout
    assert proc.returncode == 2, proc.returncode
    assert path.read_bytes() == before


@pytest.mark.parametrize("kind", sorted(BAD_FILES))
def test_file_named_for_the_id_that_does_not_load_is_unreadable_not_unknown(tmp_path, monkeypatch, kind):
    # covers: ACS-1800c-2-i
    # angle: failure
    """AC-2-i: ACS-200e.yaml that is empty, or holds `: : [`, is refused_unreadable_record naming the
    cause (not refused_unknown_id); the file is byte-identical afterwards, in process and by command."""
    path = make_repo(tmp_path, {ID: BAD_FILES[kind]})[ID]
    answer = _in_process(tmp_path, monkeypatch)
    assert answer["outcome"] == "refused_unreadable_record", answer
    assert (answer.get("reason") or "").strip(), answer
    proc = run_cli(tmp_path, *set_args(ID, *REQUEST))
    assert strict_json(proc.stdout)["outcome"] == "refused_unreadable_record", proc.stdout
    assert path.read_bytes() == BAD_FILES[kind]


@pytest.mark.parametrize("name", NAMES)
def test_read_back_that_cannot_be_done_after_the_swap_is_a_mismatch_not_failed_io(tmp_path, name):
    # covers: ACS-1800c-1
    # angle: discrimination
    """AC-1: an OSError on reading the record after the swap is answered not_landed_read_back_mismatch
    (exit 5), the reason says the record was replaced but could not be read back, value_before is
    present, value_after is null (never the requested value), and the swapped file stays (no rollback).

    Wrong version caught: the OSError falls through to failed_io, which hides that the file was swapped.
    """
    raw = variant(frozen(ID), name)
    path = make_repo(tmp_path, {ID: raw})[ID]
    proc = seam_run(tmp_path, [{"seam": "read_record", "kind": "oserror_after_swap"}], *set_args(ID, *REQUEST))
    answer = strict_json(proc.stdout)
    assert answer["outcome"] == "not_landed_read_back_mismatch", answer
    reason = (answer.get("reason") or "").lower()
    assert "replaced" in reason and "read back" in reason, answer
    assert answer.get("value_before") == "todo", answer
    assert "value_after" in answer and answer["value_after"] is None, answer
    assert proc.returncode == 5, (proc.returncode, proc.stdout[-300:])
    on_disk = path.read_bytes()
    assert on_disk != raw and b"work_status: in_progress" in on_disk
