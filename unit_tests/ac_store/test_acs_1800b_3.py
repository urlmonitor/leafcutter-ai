"""
MODULE: unit_tests/ac_store/test_acs_1800b_3.py
GOAL: Red tests for ACS-1800b-3 - two writer invocations on one record never yield
    an answer that reports a change the other one erased.

Writer A is paused deterministically at the three named stages through the
test-owned seam runner (STAGE_HOOK); B is the real command started while A is
paused.  Fixture: frozen real record ACS-200e, LF and CRLF.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800b_support import (  # noqa: E402
    NAMES, add_args, final_loads, run_cli, set_args, start_seamed, wait_for_marker,
)
from _ac_record_support import AC_RECORD_CLI, _env, answer_of, one_record  # noqa: E402

A_ARGS = set_args("ACS-200e", "work_status", "in_progress")
B_ARGS = set_args("ACS-200e", "readiness", "reviewed", "--wait-limit", "1")
NOT_LANDED_OK = {"refused_busy", "refused_changed_after_read"}


def _json_of(text: str) -> dict:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    assert len(lines) == 1, f"expected exactly one JSON answer, got {text!r}"
    return json.loads(lines[0])


def run_pause_case(tmp_path: Path, name: str, stage: str) -> dict:
    """A pauses at *stage*; B runs meanwhile; A is released.  Return both answers and the final bytes."""
    path, raw = one_record(tmp_path, "ACS-200e", name)
    marker, release = tmp_path / "paused.marker", tmp_path / "release.flag"
    hook = {"seam": "stage_hook", "kind": "block", "stage": stage, "marker": str(marker), "release": str(release)}
    a_proc = start_seamed(tmp_path, [hook], *A_ARGS)
    wait_for_marker(a_proc, marker)
    b_proc = run_cli(tmp_path, *B_ARGS)
    release.write_text("go", encoding="utf-8")
    out, err = a_proc.communicate(timeout=60)
    return {"a": _json_of(out), "b": answer_of(b_proc), "path": path, "raw": raw, "a_err": err}


def _check_invariants(case: dict) -> None:
    final = final_loads(case["path"])
    for key, field, value in (("a", "work_status", "in_progress"), ("b", "readiness", "reviewed")):
        answer = case[key]
        if answer["outcome"] == "landed":
            assert final[field] == value, f"{key} reported landed but {field} is {final[field]!r}: {case}"
        else:
            assert final[field] != value, f"{key} did not report landed ({answer['outcome']}) yet its value is in the file"


@pytest.mark.parametrize("stage", ["after_read", "before_swap"])
@pytest.mark.parametrize("name", NAMES)
def test_b_during_a_pause_before_the_swap_waits_or_is_refused_and_a_is_refused_if_changed(tmp_path, name, stage):
    # covers: ACS-1800b-3
    # angle: discrimination
    """AC-3 cases (i)/(ii): B waited, B was refused/busy, or A was refused because the record changed.

    Wrong versions caught: take no per-record lock and let the last writer win; take the lock after
    the read the new content is built from; skip the compare-before-swap check; the gate always allows.
    """
    case = run_pause_case(tmp_path, name, stage)
    a, b = case["a"], case["b"]
    waited = a["outcome"] == "landed" and b["outcome"] == "landed"
    assert (waited or b["outcome"] in NOT_LANDED_OK or a["outcome"] == "refused_changed_after_read"), (a, b)
    _check_invariants(case)
    if stage == "after_read":
        _assert_long_wait_b_lands_after_a(tmp_path / "wait", name)
        _assert_bypass_during_pause_is_refused_and_kept(tmp_path / "bypass", name)


def _assert_long_wait_b_lands_after_a(root: Path, name: str) -> None:
    """The lock spans read, build and swap: B (wait limit above the pause) waits, reads A's result, and both land."""
    root.mkdir()
    path, _raw = one_record(root, "ACS-200e", name)
    marker, release = root / "paused.marker", root / "release.flag"
    hook = {"seam": "stage_hook", "kind": "block", "stage": "after_read", "marker": str(marker), "release": str(release)}
    a_proc = start_seamed(root, [hook], *A_ARGS)
    wait_for_marker(a_proc, marker)
    b_proc = subprocess.Popen([sys.executable, str(AC_RECORD_CLI), *set_args("ACS-200e", "readiness", "reviewed",
                                                                            "--wait-limit", "30")],
                              cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=_env())
    time.sleep(0.6)
    assert b_proc.poll() is None, "B must still be waiting for the lock while A is paused"
    release.write_text("go", encoding="utf-8")
    a_out, _ = a_proc.communicate(timeout=60)
    b_out, _ = b_proc.communicate(timeout=60)
    a, b = _json_of(a_out), _json_of(b_out)
    assert a["outcome"] == "landed" and b["outcome"] == "landed", (a, b)
    final = final_loads(path)
    assert final["work_status"] == "in_progress" and final["readiness"] == "reviewed", final


def _assert_bypass_during_pause_is_refused_and_kept(root: Path, name: str) -> None:
    """A raw byte write (not the writer) during A's pause: A is refused and the file keeps the raw write."""
    root.mkdir()
    path, raw = one_record(root, "ACS-200e", name)
    hook = {"seam": "stage_hook", "kind": "bypass", "stage": "after_read",
            "find": "readiness: approved", "replace": "readiness: reviewed"}
    proc = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "ac_record_seam_runner.py"),
                           json.dumps([hook]), *A_ARGS],
                          cwd=str(root), capture_output=True, text=True, timeout=60, check=False, env=_env())
    assert answer_of(proc)["outcome"] == "refused_changed_after_read", proc.stdout
    assert path.read_bytes() == raw.replace(b"readiness: approved", b"readiness: reviewed", 1)


@pytest.mark.parametrize("name", NAMES)
def test_case_iii_pause_after_the_rename_still_reports_a_landed(tmp_path, name):
    # covers: ACS-1800b-3
    # angle: criterion
    """AC-3 case (iii): A (paused after the rename, lock held) answers landed; B waited, was refused or busy."""
    case = run_pause_case(tmp_path, name, "after_swap")
    assert case["a"]["outcome"] == "landed", case["a"]
    assert case["b"]["outcome"] in ({"landed"} | NOT_LANDED_OK), case["b"]
    _check_invariants(case)


@pytest.mark.parametrize("stage", ["after_read", "before_swap", "after_swap"])
@pytest.mark.parametrize("name", NAMES)
def test_every_landed_answer_has_its_value_in_the_final_file_in_all_three_cases(tmp_path, name, stage):
    # covers: ACS-1800b-3
    # angle: criterion
    """AC-3: for every answer with outcome landed the field holds the value it reported."""
    case = run_pause_case(tmp_path, name, stage)
    final = final_loads(case["path"])
    if case["a"]["outcome"] == "landed":
        assert final["work_status"] == "in_progress", case
    if case["b"]["outcome"] == "landed":
        assert final["readiness"] == "reviewed", case
    assert case["a"]["outcome"] in {"landed"} | NOT_LANDED_OK, case["a"]


@pytest.mark.parametrize("stage", ["after_read", "before_swap", "after_swap"])
@pytest.mark.parametrize("name", NAMES)
def test_every_change_missing_from_the_final_file_has_a_not_landed_answer(tmp_path, name, stage):
    # covers: ACS-1800b-3
    # angle: criterion
    """AC-3: when a value is not in the final file its answer outcome is not landed."""
    case = run_pause_case(tmp_path, name, stage)
    final = final_loads(case["path"])
    raw_before = load_before(case["raw"])
    if final["work_status"] != "in_progress":
        assert case["a"]["outcome"] != "landed", case
    if final["readiness"] != "reviewed":
        assert case["b"]["outcome"] != "landed", case
    assert raw_before["id"] == final["id"]


def load_before(raw: bytes) -> dict:
    """Load the original bytes."""
    import yaml
    return yaml.safe_load(raw.decode("utf-8"))


@pytest.mark.parametrize("stage", ["after_read", "before_swap", "after_swap"])
@pytest.mark.parametrize("name", NAMES)
def test_final_file_loads_as_a_valid_record_after_each_case(tmp_path, name, stage):
    # covers: ACS-1800b-3
    # angle: real_artifact
    """AC-3: the final bytes load as a mapping with the record's id, and A's answer was a writer answer."""
    case = run_pause_case(tmp_path, name, stage)
    assert final_loads(case["path"])["id"] == "ACS-200e"
    assert "outcome" in case["a"], case["a_err"]


@pytest.mark.parametrize("name", NAMES)
def test_a_bypassing_edit_after_a_read_turns_a_into_a_refusal(tmp_path, name):
    # covers: ACS-1800b-3
    # angle: reachability
    """AC-3: a tool that bypasses the writer edits the record after A's read; A answers refused_changed_after_read, exit 2."""
    one_record(tmp_path, "ACS-200e", name)
    hook = {"seam": "stage_hook", "kind": "bypass", "stage": "after_read",
            "find": "readiness: approved", "replace": "readiness: reviewed"}
    proc = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "ac_record_seam_runner.py"),
                           json.dumps([hook]), *A_ARGS],
                          cwd=str(tmp_path), capture_output=True, text=True, timeout=60, check=False, env=_env())
    answer = answer_of(proc)
    assert answer["outcome"] == "refused_changed_after_read", answer
    assert proc.returncode == 2, proc.returncode


@pytest.mark.parametrize("name", NAMES)
def test_file_stays_exactly_as_the_bypassing_tool_left_it(tmp_path, name):
    # covers: ACS-1800b-3
    # angle: discrimination
    """AC-3: final bytes equal the bypassing tool's output, not the original and not A's candidate.

    Wrong versions caught: swap in the candidate after detecting the change; roll the file back
    to the original after detecting the change.
    """
    path, raw = one_record(tmp_path, "ACS-200e", name)
    hook = {"seam": "stage_hook", "kind": "bypass", "stage": "after_read",
            "find": "readiness: approved", "replace": "readiness: reviewed"}
    proc = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "ac_record_seam_runner.py"),
                           json.dumps([hook]), *A_ARGS],
                          cwd=str(tmp_path), capture_output=True, text=True, timeout=60, check=False, env=_env())
    assert answer_of(proc)["outcome"] == "refused_changed_after_read"
    assert path.read_bytes() == raw.replace(b"readiness: approved", b"readiness: reviewed", 1)


def _stress_rounds(tmp_path: Path, rounds: int = 50) -> list[dict]:
    results = []
    for index in range(rounds):
        root = tmp_path / f"r{index}"
        root.mkdir()
        path, _raw = one_record(root, "ACS-200e", NAMES[index % 2])
        cmd_a = [sys.executable, str(Path(__file__).resolve().parents[2] / "scripts" / "ac_store" / "ac_record.py"), *A_ARGS]
        cmd_b = [cmd_a[0], cmd_a[1], *add_args("ACS-200e", "implemented_by", "scripts/c.py")]
        procs = [subprocess.Popen(c, cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=_env())
                 for c in (cmd_a, cmd_b)]
        outs = [p.communicate(timeout=120)[0] for p in procs]
        results.append({"a": _json_of(outs[0]), "b": _json_of(outs[1]), "path": path})
    return results


@pytest.fixture(scope="module")
def stress(tmp_path_factory):
    """The 50 supplementary rounds, run once for both stress tests."""
    guard = Path(__file__).resolve().parents[2] / "scripts" / "ac_store" / "_ac_record_guard.py"
    assert guard.exists(), "the per-record exclusion (_ac_record_guard) does not exist, so random rounds prove nothing"
    return _stress_rounds(tmp_path_factory.mktemp("stress"))


def test_fifty_round_stress_every_landed_answer_is_in_the_final_file(stress):
    # covers: ACS-1800b-3
    # angle: boundary
    """AC-3 (supplementary): in each of 50 rounds a landed answer's value is in the final file."""
    assert len(stress) == 50
    for case in stress:
        final = final_loads(case["path"])
        if case["a"]["outcome"] == "landed":
            assert final["work_status"] == "in_progress", case
        if case["b"]["outcome"] == "landed":
            assert "scripts/c.py" in final["implemented_by"], case
        assert case["a"]["outcome"] in {"landed"} | NOT_LANDED_OK, case["a"]
        assert case["b"]["outcome"] in {"landed"} | NOT_LANDED_OK, case["b"]


def test_fifty_round_stress_final_file_always_loads(stress):
    # covers: ACS-1800b-3
    # angle: boundary
    """AC-3 (supplementary): in each of 50 rounds the final file loads as a valid record."""
    assert len(stress) == 50
    for case in stress:
        assert final_loads(case["path"])["id"] == "ACS-200e"
        assert case["a"]["outcome"] != "failed_io" and case["b"]["outcome"] != "failed_io", case
