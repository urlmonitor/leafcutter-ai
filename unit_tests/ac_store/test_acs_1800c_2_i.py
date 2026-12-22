"""
MODULE: unit_tests/ac_store/test_acs_1800c_2_i.py
GOAL: Red tests for ACS-1800c-2-i - no error escapes the writer as an exception or a traceback,
    from the module entry or from the command.  Three frozen real records (LF and CRLF): BO-202
    with a second column-0 work_status line, ACS-200e that cannot be read, ACS-200e cut off so
    that it does not load.  Also the KI-BO-023 regression file pointed at the writer.
"""
from __future__ import annotations

import errno
import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "ac_store"))

import _ac_record_parity as parity  # noqa: E402
from _ac_record_1800b_support import set_args  # noqa: E402
from _ac_record_1800c_support import (  # noqa: E402
    NAMES, cut_off, duplicate_work_status_line, make_repo, seam_run, strict_json,
)
from _ac_record_support import frozen, variant  # noqa: E402

KI_STEM = "test_ki_bo_023_valueerror_escapes_call_sites"
FAULTS = ["duplicate_key", "unreadable", "cut_off"]
WANT = {"duplicate_key": "refused_duplicate_key", "unreadable": "refused_unreadable_record",
        "cut_off": "refused_unreadable_record"}
REQUEST = ("work_status", "in_progress")


def _build(root: Path, fault: str, name: str) -> tuple[str, Path]:
    """Build the faulty store of *fault* under *root*; return (record id, record path)."""
    ac_id = "BO-202" if fault == "duplicate_key" else "ACS-200e"
    raw = variant(frozen(ac_id), name)
    if fault == "duplicate_key":
        raw = duplicate_work_status_line(raw)
    elif fault == "cut_off":
        raw = cut_off(raw)
    path = make_repo(root, {ac_id: raw})[ac_id]
    if fault == "unreadable" and os.geteuid() != 0:
        path.chmod(0o000)
    return ac_id, path


def _deny_specs(fault: str) -> list[dict]:
    """Under root chmod does not fire: an injected permission fault stands in."""
    if fault == "unreadable" and os.geteuid() == 0:
        return [{"seam": "deny_read", "name": "ACS-200e.yaml"}]
    return []


@pytest.fixture
def faulty(tmp_path):
    """Factory: (fault, name) -> (id, path, specs); permissions restored on teardown."""
    made = []

    def build(fault: str, name: str):
        root = tmp_path / f"{fault}-{name}"
        root.mkdir()
        ac_id, path = _build(root, fault, name)
        made.append(path)
        return root, ac_id, path, _deny_specs(fault)

    yield build
    for path in made:
        if path.exists():
            path.chmod(0o644)


def _in_process(root: Path, ac_id: str, fault: str, monkeypatch):
    import ac_record  # noqa: PLC0415 (absent until ACS-1800a is built; present from main)

    monkeypatch.chdir(root)
    if _deny_specs(fault):
        real = Path.read_bytes

        def read_bytes(self):
            if self.name == "ACS-200e.yaml":
                raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(self))
            return real(self)

        monkeypatch.setattr(Path, "read_bytes", read_bytes)
    return ac_record.set_field(ac_id, *REQUEST)


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("name", NAMES)
def test_module_entry_returns_a_non_landed_answer_naming_the_cause_for_three_faulty_records(
    faulty, monkeypatch, fault, name
):
    # covers: ACS-1800c-2-i
    # angle: discrimination
    """AC-2-i: set_field in process returns refused_duplicate_key / refused_unreadable_record /
    refused_unreadable_record with a reason naming the cause. Guards KI-BO-023.

    Wrong versions caught: let the ValueError for a duplicated key escape the module entry; report a
    permission error on reading as failed_write (or as an unknown id).
    """
    root, ac_id, _path, _specs = faulty(fault, name)
    answer = _in_process(root, ac_id, fault, monkeypatch)
    assert answer["outcome"] == WANT[fault], answer
    reason = (answer.get("reason") or "").lower()
    assert reason, answer
    if fault == "unreadable":
        assert "permission" in reason, answer
    if fault == "duplicate_key":
        assert "work_status" in reason, answer


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("name", NAMES)
def test_no_exception_escapes_the_module_entry(faulty, monkeypatch, fault, name):
    # covers: ACS-1800c-2-i
    # angle: criterion
    """AC-2-i: the three in-process calls, and add_item, complete without raising (no pytest.raises, no try)."""
    import ac_record  # noqa: PLC0415

    root, ac_id, _path, _specs = faulty(fault, name)
    answer = _in_process(root, ac_id, fault, monkeypatch)
    assert answer["outcome"] != "landed", answer
    added = ac_record.add_item(ac_id, "depends_on", "ACS-1")
    assert isinstance(added, dict) and "outcome" in added, added
    if fault != "duplicate_key":  # a duplicated work_status does not stop an unrelated list field
        assert added["outcome"] != "landed", added


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("name", NAMES)
def test_command_never_prints_a_traceback_on_either_stream(faulty, fault, name):
    # covers: ACS-1800c-2-i
    # angle: reachability
    """AC-2-i: the real command on each faulty copy prints no traceback on stdout or stderr
    and exits non-zero with the documented refused status (2)."""
    root, _ac_id, _path, specs = faulty(fault, name)
    proc = seam_run(root, specs, *set_args(_ac_id, *REQUEST))
    assert "Traceback" not in proc.stdout and "Traceback" not in proc.stderr, proc.stderr[-500:]
    assert proc.returncode == 2, (proc.returncode, proc.stdout[-300:])


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("name", NAMES)
def test_each_command_run_prints_exactly_one_json_answer(faulty, fault, name):
    # covers: ACS-1800c-2-i
    # angle: criterion
    """AC-2-i: stdout of each of the three runs is one JSON document naming the expected outcome."""
    root, ac_id, _path, specs = faulty(fault, name)
    proc = seam_run(root, specs, *set_args(ac_id, *REQUEST))
    assert strict_json(proc.stdout)["outcome"] == WANT[fault], proc.stdout
    assert json.loads(proc.stdout)["id"] == ac_id


def test_ki_bo_023_regression_file_runs_against_the_writer(tmp_path, monkeypatch):
    # covers: ACS-1800c-2-i
    # angle: criterion
    """AC-2-i: the KI-BO-023 regression file, adapted per ACS-1800a-2 notes (the writer's answer is
    read where the exception was caught; the expectedFailure decorators come off), runs green under the
    call-counting plugin with every collected test passing."""
    monkeypatch.setitem(parity.ORIGINALS, KI_STEM, REPO_ROOT / "unit_tests" / "build_orchestration" / f"{KI_STEM}.py")
    parity.assert_parity(KI_STEM, tmp_path)
