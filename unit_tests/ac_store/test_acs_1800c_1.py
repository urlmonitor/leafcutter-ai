"""
MODULE: unit_tests/ac_store/test_acs_1800c_1.py
GOAL: Red tests for ACS-1800c-1 - the answer reports the value read back from disk after
    the swap, never the value requested.  Fixture: frozen real record ACS-200e (todo), LF
    and CRLF; the two faults act on the real file between the real swap and the real
    read-back through the test-owned seam runner.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800b_support import set_args  # noqa: E402
from _ac_record_1800c_support import (  # noqa: E402
    NAMES, answer_of, bypass_spec, restore_original_spec, run_cli, seam_run,
)
from _ac_record_support import one_record  # noqa: E402

REQUEST = set_args("ACS-200e", "work_status", "in_progress")


def _restored(tmp_path: Path, name: str):
    path, raw = one_record(tmp_path, "ACS-200e", name)
    proc = seam_run(tmp_path, [restore_original_spec()], *REQUEST)
    return path, raw, proc, answer_of(proc)


def _bypassed(tmp_path: Path, name: str):
    path, raw = one_record(tmp_path, "ACS-200e", name)
    spec = bypass_spec("after_swap", "work_status: in_progress", "work_status: done")
    proc = seam_run(tmp_path, [spec], *REQUEST)
    return path, raw, proc, answer_of(proc)


@pytest.mark.parametrize("name", NAMES)
def test_cli_landed_answer_reports_landed_for_work_status_in_progress(tmp_path, name):
    # covers: ACS-1800c-1
    # angle: reachability
    """AC-1: the real set-field command on frozen ACS-200e answers landed and exits 0."""
    _path, _raw = one_record(tmp_path, "ACS-200e", name)
    proc = run_cli(tmp_path, *REQUEST)
    answer = answer_of(proc)
    assert answer["outcome"] == "landed", answer
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize("name", NAMES)
def test_value_before_and_after_come_from_disk_reads(tmp_path, name):
    # covers: ACS-1800c-1
    # angle: real_artifact
    """AC-1: landed run reports todo before and in_progress after; the two fault runs report
    what the disk holds (todo / done), so neither value can be an echo of the request."""
    (tmp_path / "landed").mkdir()
    one_record(tmp_path / "landed", "ACS-200e", name)
    answer = answer_of(run_cli(tmp_path / "landed", *REQUEST))
    assert (answer["outcome"], answer.get("value_before"), answer.get("value_after")) == (
        "landed", "todo", "in_progress"), answer
    for label, run in (("restored", _restored), ("bypassed", _bypassed)):
        root = tmp_path / label
        root.mkdir()
        _p, _r, _proc, fault = run(root, name)
        assert fault.get("value_before") == "todo", (label, fault)
        assert fault.get("value_after") in ("todo", "done"), (label, fault)
        assert fault.get("value_after") != "in_progress", (label, fault)


@pytest.mark.parametrize("name", NAMES)
def test_swap_that_restores_the_original_bytes_is_reported_not_landed(tmp_path, name):
    # covers: ACS-1800c-1
    # angle: discrimination
    """AC-1: the swap puts the original bytes back; the answer is not_landed_read_back_mismatch, exit 5.

    Wrong versions caught: echo the requested value as value_after; compare against the candidate
    bytes held in memory instead of a fresh read of the file; report landed after the rename
    without reading the file back.
    """
    path, raw, proc, answer = _restored(tmp_path, name)
    assert path.read_bytes() == raw, "the fault must leave the original bytes on disk"
    assert answer["outcome"] == "not_landed_read_back_mismatch", answer
    assert proc.returncode == 5, (proc.returncode, proc.stderr)
    assert answer.get("value_after") == "todo", answer
    assert answer.get("value_before") == "todo", answer
    assert answer.get("value_after") != "in_progress", answer


@pytest.mark.parametrize("name", NAMES)
def test_value_after_is_todo_when_the_original_is_back_on_disk(tmp_path, name):
    # covers: ACS-1800c-1
    # angle: discrimination
    """AC-1: with the original bytes back on disk value_after is todo, not the requested in_progress.

    Wrong version caught: echo the requested value as value_after.
    """
    _path, _raw, _proc, answer = _restored(tmp_path, name)
    assert answer.get("value_after") == "todo", answer
    assert answer.get("value_before") == "todo", answer


@pytest.mark.parametrize("name", NAMES)
def test_bypassing_tool_setting_done_after_the_swap_is_reported_with_value_after_done(tmp_path, name):
    # covers: ACS-1800c-1
    # angle: discrimination
    """AC-1: a bypassing tool sets work_status done between swap and read-back; not landed, exit 5.

    Wrong versions caught: echo the requested value as value_after; read back only the target
    field and ignore the answer's differing value.
    """
    path, _raw, proc, answer = _bypassed(tmp_path, name)
    assert b"work_status: done" in path.read_bytes(), "the fault must leave done on disk"
    assert answer["outcome"] == "not_landed_read_back_mismatch", answer
    assert proc.returncode == 5, (proc.returncode, proc.stderr)
    assert answer.get("value_after") == "done", answer
    assert answer.get("value_after") != "in_progress", answer


@pytest.mark.parametrize("name", NAMES)
def test_value_after_is_done_when_the_file_says_done(tmp_path, name):
    # covers: ACS-1800c-1
    # angle: criterion
    """AC-1: in the bypass run value_after is done - neither the requested nor the original value."""
    _path, _raw, _proc, answer = _bypassed(tmp_path, name)
    assert answer.get("value_after") == "done", answer
    assert answer.get("value_before") == "todo", answer
