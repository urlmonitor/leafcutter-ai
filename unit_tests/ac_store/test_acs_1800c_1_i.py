"""
MODULE: unit_tests/ac_store/test_acs_1800c_1_i.py
GOAL: Red tests for ACS-1800c-1-i - a read-back mismatch is reported, naming every differing
    field, and the file is left as found (no rollback); the lock is held through the read-back.
    Fixture: frozen real record ACS-200e, LF and CRLF; pauses and the bypassing tool use
    STAGE_HOOK at after_swap through the test-owned seam runner.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800b_support import set_args, wait_for_marker  # noqa: E402
from _ac_record_1800c_support import (  # noqa: E402
    NAMES, answer_of, block_spec, bypass_spec, run_cli, seam_run, seam_start, strict_json,
)
from _ac_record_support import AC_RECORD_CLI, _env, load, one_record  # noqa: E402

A_ARGS = set_args("ACS-200e", "work_status", "in_progress")


def _readiness_bypass(tmp_path: Path, name: str):
    path, raw = one_record(tmp_path, "ACS-200e", name)
    snapshot = tmp_path / "left_by_bypassing_tool.bytes"
    spec = bypass_spec("after_swap", "readiness: approved", "readiness: reviewed", snapshot)
    proc = seam_run(tmp_path, [spec], *A_ARGS)
    return path, raw, snapshot, proc, answer_of(proc)


@pytest.mark.parametrize("name", NAMES)
def test_mismatch_in_another_field_is_reported_not_landed_because_that_field_differs(tmp_path, name):
    # covers: ACS-1800c-1-i
    # angle: reachability
    """AC-1-i: a bypassing tool sets readiness reviewed after the swap; the answer is
    not_landed_read_back_mismatch (exit 5) and its reason says a field other than work_status differs.

    Wrong version caught: compare only the target field in the read-back (it reports landed).
    """
    path, _raw, _snap, proc, answer = _readiness_bypass(tmp_path, name)
    assert load(path.read_bytes())["work_status"] == "in_progress", "the writer's own change is on disk"
    assert answer["outcome"] == "not_landed_read_back_mismatch", answer
    assert proc.returncode == 5, (proc.returncode, proc.stderr)
    reason = (answer.get("reason") or "").lower()
    assert "readiness" in reason or "other than work_status" in reason, answer


@pytest.mark.parametrize("name", NAMES)
def test_answer_names_readiness_as_the_differing_field(tmp_path, name):
    # covers: ACS-1800c-1-i
    # angle: criterion
    """AC-1-i: differing_fields equals ["readiness"] and the answer says the file was left as found."""
    _path, _raw, _snap, _proc, answer = _readiness_bypass(tmp_path, name)
    assert answer.get("differing_fields") == ["readiness"], answer
    assert "left as found" in (answer.get("reason") or "").lower(), answer


@pytest.mark.parametrize("name", NAMES)
def test_no_rollback_after_the_swap_leaves_the_bypassing_tools_bytes(tmp_path, name):
    # covers: ACS-1800c-1-i
    # angle: discrimination
    """AC-1-i: the final bytes equal the file as the bypassing tool left it (snapshot taken right
    after its own write), on a run that really ended in a read-back mismatch.

    Wrong versions caught: restore the original bytes after a read-back mismatch; make a second
    write attempt after a read-back mismatch; (guards the removed KI-ACS-017 restore).
    """
    path, raw, snapshot, _proc, answer = _readiness_bypass(tmp_path, name)
    assert answer["outcome"] == "not_landed_read_back_mismatch", answer
    left = snapshot.read_bytes()
    assert left != raw and b"readiness: reviewed" in left
    assert path.read_bytes() == left


@pytest.mark.parametrize("name", NAMES)
def test_first_writer_reads_back_before_the_second_can_change_the_record(tmp_path, name):
    # covers: ACS-1800c-1-i
    # angle: discrimination
    """AC-1-i: A is blocked after its swap (lock held, read-back not run); B (short wait limit) cannot
    act; after A resumes, A answers landed and B has not changed the record.

    Wrong version caught: release the lock before the read-back.
    """
    path, _raw = one_record(tmp_path, "ACS-200e", name)
    marker, release = tmp_path / "a.marker", tmp_path / "a.release"
    read_marker, read_release = tmp_path / "a.read.marker", tmp_path / "a.read.release"
    read_block = {"seam": "read_record", "kind": "block_after_swap",
                  "marker": str(read_marker), "release": str(read_release)}
    a_proc = seam_start(tmp_path, [block_spec("after_swap", marker, release), read_block], *A_ARGS)
    wait_for_marker(a_proc, marker)
    on_disk_while_blocked = path.read_bytes()
    b_answer = answer_of(run_cli(tmp_path, *set_args("ACS-200e", "readiness", "reviewed", "--wait-limit", "1")))
    assert path.read_bytes() == on_disk_while_blocked, "B changed the record while A had not read back"
    release.write_text("go", encoding="utf-8")
    wait_for_marker(a_proc, read_marker)
    c_proc = subprocess.Popen([sys.executable, str(AC_RECORD_CLI),
                               *set_args("ACS-200e", "readiness", "reviewed", "--wait-limit", "30")],
                              cwd=str(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=_env())
    time.sleep(0.6)
    assert c_proc.poll() is None, "a second writer with a long wait limit must still be waiting during A's read-back"
    assert path.read_bytes() == on_disk_while_blocked, "the file must still hold A's candidate while A is paused"
    read_release.write_text("go", encoding="utf-8")
    a_out, _err = a_proc.communicate(timeout=60)
    a_answer = strict_json(a_out)
    assert a_answer["outcome"] == "landed", a_answer
    assert b_answer["outcome"] == "refused_busy", b_answer
    c_out, _ = c_proc.communicate(timeout=60)
    assert strict_json(c_out)["outcome"] == "landed"
    assert load(path.read_bytes())["readiness"] == "reviewed"


@pytest.mark.parametrize("name", NAMES)
def test_second_writer_waits_or_is_refused_during_the_first_read_back(tmp_path, name):
    # covers: ACS-1800c-1-i
    # angle: criterion
    """AC-1-i: B with a long wait limit is still waiting, and the file is untouched, while A is
    blocked at after_swap; when A resumes B lands (it waited)."""
    path, _raw = one_record(tmp_path, "ACS-200e", name)
    marker, release = tmp_path / "a.marker", tmp_path / "a.release"
    a_proc = seam_start(tmp_path, [block_spec("after_swap", marker, release)], *A_ARGS)
    wait_for_marker(a_proc, marker)
    on_disk = path.read_bytes()
    b_proc = subprocess.Popen([sys.executable, str(AC_RECORD_CLI),
                               *set_args("ACS-200e", "readiness", "reviewed", "--wait-limit", "30")],
                              cwd=str(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=_env())
    time.sleep(0.6)
    assert b_proc.poll() is None, "B must still be waiting while A is paused after its swap"
    assert path.read_bytes() == on_disk
    release.write_text("go", encoding="utf-8")
    a_out, _ = a_proc.communicate(timeout=60)
    b_out, _ = b_proc.communicate(timeout=60)
    assert strict_json(a_out)["outcome"] == "landed"
    assert strict_json(b_out)["outcome"] == "landed"
    final = load(path.read_bytes())
    assert final["work_status"] == "in_progress" and final["readiness"] == "reviewed", final
