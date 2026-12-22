"""
MODULE: unit_tests/ac_store/test_acs_1800b_4.py
GOAL: Red tests for ACS-1800b-4 - asking for the value a record already holds does
    not open the record for writing (already_set), paired with a landing control.

Fixture: frozen real record ACS-200e (work_status todo), LF and CRLF.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800b_support import NAMES, run_cli, set_args  # noqa: E402
from _ac_record_support import _env, answer_of, one_record  # noqa: E402

SAME = set_args("ACS-200e", "work_status", "todo")
CHANGE = set_args("ACS-200e", "work_status", "in_progress")


@pytest.mark.parametrize("name", NAMES)
def test_setting_the_current_value_answers_already_set_with_the_value_read_from_disk(tmp_path, name):
    # covers: ACS-1800b-4
    # angle: reachability
    """AC-4: already_set, exit 0, value_before and value_after both todo, read from the file."""
    one_record(tmp_path, "ACS-200e", name)
    proc = run_cli(tmp_path, *SAME)
    answer = answer_of(proc)
    assert answer["outcome"] == "already_set", answer
    assert answer["value_before"] == "todo" and answer["value_after"] == "todo", answer
    assert proc.returncode == 0


@pytest.mark.parametrize("name", NAMES)
def test_already_set_leaves_bytes_mtime_and_inode_unchanged(tmp_path, name):
    # covers: ACS-1800b-4
    # angle: discrimination
    """AC-4: bytes, st_mtime_ns and st_ino are equal before and after the already_set run.

    Wrong versions caught: write the identical bytes back and report already_set; swap a new
    file in before comparing the values.
    """
    path, raw = one_record(tmp_path, "ACS-200e", name)
    os.utime(path, ns=(1_000_000_000_000_000_000, 1_000_000_000_000_000_000))
    before = path.stat()
    answer = answer_of(run_cli(tmp_path, *SAME))
    assert answer["outcome"] == "already_set", answer
    after = path.stat()
    assert path.read_bytes() == raw
    assert (after.st_mtime_ns, after.st_ino) == (before.st_mtime_ns, before.st_ino)


@pytest.mark.parametrize("name", NAMES)
def test_already_set_creates_no_temporary_copy_during_the_run(tmp_path, name):
    # covers: ACS-1800b-4
    # angle: criterion
    """AC-4: no new directory entry ever appears while the already_set run is in flight."""
    path, _raw = one_record(tmp_path, "ACS-200e", name)
    seen: set[str] = set()
    stop = threading.Event()
    base = set(os.listdir(path.parent))

    def poll():
        while not stop.is_set():
            seen.update(set(os.listdir(path.parent)) - base)

    thread = threading.Thread(target=poll)
    thread.start()
    try:
        proc = subprocess.run([sys.executable, str(Path(__file__).resolve().parents[2] / "scripts" / "ac_store" / "ac_record.py"), *SAME],
                              cwd=str(tmp_path), capture_output=True, text=True, timeout=60, check=False, env=_env())
    finally:
        stop.set()
        thread.join()
    assert answer_of(proc)["outcome"] == "already_set"
    assert not seen, f"entries appeared during the run: {sorted(seen)}"


@pytest.mark.parametrize("name", NAMES)
def test_pairing_control_setting_in_progress_afterwards_lands(tmp_path, name):
    # covers: ACS-1800b-4
    # angle: criterion
    """AC-4: in the same run, work_status in_progress on the same copy answers landed."""
    one_record(tmp_path, "ACS-200e", name)
    assert answer_of(run_cli(tmp_path, *SAME))["outcome"] == "already_set"
    answer = answer_of(run_cli(tmp_path, *CHANGE))
    assert answer["outcome"] == "landed", answer
    assert answer["value_before"] == "todo" and answer["value_after"] == "in_progress", answer


@pytest.mark.parametrize("name", NAMES)
def test_landed_change_replaces_the_file_so_its_inode_changes(tmp_path, name):
    # covers: ACS-1800b-4
    # angle: real_artifact
    """AC-4: the already_set run keeps the inode; the landed change gives the record a new one."""
    path, _raw = one_record(tmp_path, "ACS-200e", name)
    first = path.stat().st_ino
    assert answer_of(run_cli(tmp_path, *SAME))["outcome"] == "already_set"
    assert path.stat().st_ino == first
    assert answer_of(run_cli(tmp_path, *CHANGE))["outcome"] == "landed"
    assert path.stat().st_ino != first
