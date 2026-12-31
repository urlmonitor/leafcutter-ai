"""
MODULE: unit_tests/ac_store/test_acs_1800e_1_i.py
GOAL: Tests for ACS-1800e-1-i - a work_status change to anything other than done (and any
    change to another field) needs no proof and never consults the oracle, including moving
    a done record back to todo.
    Fixture: frozen real record ACS-200e (LF and CRLF) in a real ``git init`` repository with
    no test linked to it; the real command runs in a child through the test-owned runner
    ac_record_seam_runner_1800e_1i.py, which rigs ``_ac_record_done.start_oracle_child`` to
    raise AssertionError and counts calls to ``_ac_record_done.obtain_verdict``.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800e_support import (  # noqa: E402
    AC_ID,
    clean_env,
    done_args,
    loaded_work_status,
    make_repo,
)
from _ac_record_support import answer_of  # noqa: E402

RUNNER = Path(__file__).resolve().parent / "ac_record_seam_runner_1800e_1i.py"
ENDINGS = ("lf", "crlf")


def _status_args(value: str) -> list[str]:
    return ["set-field", "--id", AC_ID, "--field", "work_status", "--value-json", json.dumps(value)]


def _rigged(repo, log: Path, args: list[str]) -> tuple[subprocess.CompletedProcess, dict | None, dict]:
    """Run the real command with the oracle rigged; return (process, answer or None, counts)."""
    proc = subprocess.run([sys.executable, str(RUNNER), str(log), *args], cwd=str(repo.root),
                          capture_output=True, text=True, timeout=300, check=False, env=clean_env())
    assert log.exists(), f"the rigged runner wrote no counts (exit {proc.returncode}): {proc.stderr[-600:]}"
    counts = json.loads(log.read_text(encoding="utf-8"))
    try:
        answer = answer_of(proc)
    except (AssertionError, pytest.fail.Exception):
        answer = None
    return proc, answer, counts


def _make_done_repo(tmp_path: Path, ending: str):
    """A repository whose ACS-200e record loads work_status done (byte-level edit of the frozen todo line)."""
    repo = make_repo(tmp_path, ending=ending, test=None)
    data = repo.bytes()
    assert data.count(b"work_status: todo") == 1, "the frozen record must hold exactly one work_status line"
    repo.record.write_bytes(data.replace(b"work_status: todo", b"work_status: done"))
    assert loaded_work_status(repo.bytes()) == "done"
    return repo


@pytest.mark.parametrize("ending", ENDINGS)
def test_todo_to_in_progress_and_back_land_with_the_oracle_rigged_to_fail(tmp_path, ending):
    # covers: ACS-1800e-1-i
    # angle: reachability
    """AC-1: todo -> in_progress, then in_progress -> todo, through the real command; both answers are landed."""
    repo = make_repo(tmp_path, ending=ending, test=None)
    assert loaded_work_status(repo.bytes()) == "todo"

    proc1, first, _ = _rigged(repo, tmp_path / "c1.json", _status_args("in_progress"))
    assert first is not None and first["outcome"] == "landed", (proc1.returncode, first, proc1.stderr[-400:])
    assert loaded_work_status(repo.bytes()) == "in_progress"

    proc2, second, _ = _rigged(repo, tmp_path / "c2.json", _status_args("todo"))
    assert second is not None and second["outcome"] == "landed", (proc2.returncode, second, proc2.stderr[-400:])
    assert loaded_work_status(repo.bytes()) == "todo"
    assert proc1.returncode == 0 and proc2.returncode == 0


@pytest.mark.parametrize("ending", ENDINGS)
def test_the_oracle_was_not_called_for_non_done_transitions(tmp_path, ending):
    # covers: ACS-1800e-1-i
    # angle: discrimination
    """AC-1: launcher and obtain_verdict counts are zero for both transitions and a notes change; no done_proof import.

    Control (the rig is live, so zero is not vacuous): the same rigged run asked for done DOES reach
    the launcher and fails the run on the AssertionError.
    """
    repo = make_repo(tmp_path, ending=ending, test=None)
    requests = (("in_progress", _status_args("in_progress")), ("todo", _status_args("todo")),
                ("notes", ["set-field", "--id", AC_ID, "--field", "notes", "--value-json", '"a changed note"']))
    for index, (label, args) in enumerate(requests):
        proc, answer, counts = _rigged(repo, tmp_path / f"n{index}.json", args)
        assert answer is not None and answer["outcome"] == "landed", (label, proc.returncode, answer, proc.stderr[-400:])
        assert counts["launcher_calls"] == 0, f"{label}: the oracle launcher was called {counts['launcher_calls']}x"
        assert counts["verdict_calls"] == 0, f"{label}: a verdict was requested {counts['verdict_calls']}x"
        assert counts["done_proof_imported"] is False, f"{label}: the writer process imported done_proof"

    _, _, control = _rigged(repo, tmp_path / "control.json", done_args())
    assert control["verdict_calls"] == 1 and control["launcher_calls"] == 1, (
        f"the control done request must reach the rigged oracle exactly once: {control}")


@pytest.mark.parametrize("ending", ENDINGS)
def test_demotion_from_done_to_todo_lands_without_an_oracle_call(tmp_path, ending):
    # covers: ACS-1800e-1-i
    # angle: criterion
    """AC-2: a copy of ACS-200e whose work_status is done, rigged oracle; set todo lands and no call is made."""
    repo = _make_done_repo(tmp_path, ending)
    proc, answer, counts = _rigged(repo, tmp_path / "demote.json", _status_args("todo"))
    assert answer is not None and answer["outcome"] == "landed", (proc.returncode, answer, proc.stderr[-400:])
    assert loaded_work_status(repo.bytes()) == "todo"
    assert counts["launcher_calls"] == 0, counts


@pytest.mark.parametrize("ending", ENDINGS)
def test_demotion_does_not_start_the_oracle(tmp_path, ending):
    # covers: ACS-1800e-1-i
    # angle: criterion
    """AC-2: the same demotion run observes the oracle-launch and verdict counters at zero."""
    repo = _make_done_repo(tmp_path, ending)
    _, _, counts = _rigged(repo, tmp_path / "demote_counts.json", _status_args("todo"))
    assert counts["launcher_calls"] == 0, counts
    assert counts["verdict_calls"] == 0, counts
    assert counts["done_proof_imported"] is False, counts
