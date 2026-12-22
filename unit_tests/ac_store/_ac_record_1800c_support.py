"""
MODULE: unit_tests/ac_store/_ac_record_1800c_support.py
GOAL: Shared helpers for the ACS-1800c red tests (honest answer: read-back, one JSON answer,
    one implementation).  Builds on _ac_record_support / _ac_record_1800b_support; every
    record is a frozen byte copy of a REAL store record, LF and CRLF.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800b_support import set_args, wait_for_marker  # noqa: E402
from _ac_record_support import (  # noqa: E402
    AC_RECORD_CLI,
    _env,
    answer_of,
    frozen,
    make_store,
    run_cli,
    variant,
)

SEAM_RUNNER_1800C = Path(__file__).resolve().parent / "ac_record_seam_runner_1800c.py"
NAMES = ["lf", "crlf"]
SUCCESS = ("landed", "already_set")
EXIT_OF = {"internal_error": 1, "refused_busy": 3, "failed_write": 4, "not_landed_read_back_mismatch": 5}


def expected_exit(outcome: str) -> int:
    """The documented exit status of *outcome* (ACS-1800c-2 delivers_to contract)."""
    if outcome in SUCCESS:
        return 0
    return EXIT_OF.get(outcome, 2)


def seam_run(cwd: Path, specs: list[dict], *argv: str) -> subprocess.CompletedProcess:
    """Run the real command through the 1800c seam runner and wait."""
    return subprocess.run([sys.executable, str(SEAM_RUNNER_1800C), json.dumps(specs), *argv], cwd=str(cwd),
                          capture_output=True, text=True, timeout=60, check=False, env=_env())


def seam_start(cwd: Path, specs: list[dict], *argv: str) -> subprocess.Popen:
    """Start the real command through the 1800c seam runner without waiting."""
    return subprocess.Popen([sys.executable, str(SEAM_RUNNER_1800C), json.dumps(specs), *argv], cwd=str(cwd),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=_env())


def block_spec(stage: str, marker: Path, release: Path) -> dict:
    """A stage hook that blocks the writer at *stage* until *release* exists."""
    return {"seam": "stage_hook", "kind": "block", "stage": stage, "marker": str(marker), "release": str(release)}


def restore_original_spec() -> dict:
    """The swap puts the original bytes back (ACS-1800c-1 fault one)."""
    return {"seam": "replace_record", "kind": "restore_original"}


def bypass_spec(stage: str, find: str, replace: str, snapshot: Path | None = None) -> dict:
    """A tool that bypasses the writer edits the file at *stage*."""
    if snapshot is None:
        return {"seam": "stage_hook", "kind": "bypass", "stage": stage, "find": find, "replace": replace}
    return {"seam": "stage_hook", "kind": "bypass_snapshot", "stage": stage, "find": find,
            "replace": replace, "snapshot": str(snapshot)}


class NonStrictJson(ValueError):
    """A JSON constant (NaN, Infinity) a strict parser refuses."""


def strict_json(text: str) -> dict:
    """Parse *text* as exactly one strict JSON document (no NaN, no trailing text)."""
    def refuse(token: str):
        raise NonStrictJson(token)

    stripped = text.rstrip("\n")
    assert stripped and "\n" not in stripped.strip(), f"stdout is not exactly one line of JSON: {text[:300]!r}"
    doc = json.loads(stripped, parse_constant=refuse)
    assert isinstance(doc, dict), doc
    return doc


def make_repo(root: Path, records: dict[str, bytes]) -> dict[str, Path]:
    """A temporary git repository: the store holding *records* and a test tree with nothing tagged for them."""
    paths = make_store(root, records)
    tests = root / "unit_tests"
    tests.mkdir(exist_ok=True)
    (tests / "test_untagged.py").write_text("def test_nothing_tagged():\n    assert True\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True, timeout=60)
    return paths


def duplicate_work_status_line(raw: bytes) -> bytes:
    """Insert a second column-0 work_status line after the first (edit of the real bytes, not a new record)."""
    lines = raw.split(b"\n")
    at = next(i for i, ln in enumerate(lines) if ln.startswith(b"work_status:"))
    lines.insert(at + 1, lines[at])
    return b"\n".join(lines)


def cut_off(raw: bytes) -> bytes:
    """Cut the real record off inside a quoted value so that it does not load."""
    marker = re.search(rb'it_requirements:\r?\n  - "', raw)
    assert marker, "the real record has no quoted it_requirements item to cut in"
    cut = raw[: marker.end() + 12]
    with pytest.raises(yaml.YAMLError):
        yaml.safe_load(cut.decode("utf-8"))
    return cut


def new_store_root(base: Path, label: str) -> Path:
    """A fresh empty directory under *base*."""
    root = base / label
    root.mkdir()
    return root


# The fourteen outcomes of ACS-1800c-2: id, expected outcome.
CASES = [
    "landed", "already_set", "unknown_id", "unknown_field", "duplicate_key", "value_not_allowed",
    "unreadable_record", "changed_after_read", "busy", "no_authority", "done_without_proof",
    "candidate_check", "failed_write", "internal_error",
]
EXPECTED = {
    "landed": "landed", "already_set": "already_set", "unknown_id": "refused_unknown_id",
    "unknown_field": "refused_unknown_field", "duplicate_key": "refused_duplicate_key",
    "value_not_allowed": "refused_value_not_allowed", "unreadable_record": "refused_unreadable_record",
    "changed_after_read": "refused_changed_after_read", "busy": "refused_busy",
    "no_authority": "refused_no_authority", "done_without_proof": "refused_done_proof",
    "candidate_check": "refused_candidate_check", "failed_write": "failed_write",
    "internal_error": "internal_error",
}
_PLAIN = {
    "landed": ("ACS-200e", "work_status", "in_progress"),
    "already_set": ("ACS-200e", "work_status", "todo"),
    "unknown_id": ("ACS-9999z", "work_status", "in_progress"),
    "unknown_field": ("ACS-200e", "work_stauts", "in_progress"),
    "duplicate_key": ("BO-202", "work_status", "in_progress"),
    "value_not_allowed": ("ACS-200e", "work_status", "finished"),
    "unreadable_record": ("ACS-200e", "work_status", "in_progress"),
    "no_authority": ("ACS-200e", "criteria", "Given nothing\nWhen nothing\nThen nothing\n"),
    "done_without_proof": ("ACS-200e", "work_status", "done"),
}


def run_case(tmp_path: Path, case: str, name: str) -> dict:
    """Run request *case* as the real command in a fresh temporary repository; return what was seen."""
    root = new_store_root(tmp_path, f"{case}-{name}")
    records = {"ACS-200e": variant(frozen("ACS-200e"), name), "BO-202": variant(frozen("BO-202"), name)}
    if case == "duplicate_key":
        records["BO-202"] = duplicate_work_status_line(records["BO-202"])
    if case == "unreadable_record":
        records["ACS-200e"] = cut_off(records["ACS-200e"])
    paths = make_repo(root, records)
    seen = {"root": root, "paths": paths, "raw": records}
    if case in _PLAIN:
        ac_id, field, value = _PLAIN[case]
        proc = run_cli(root, *set_args(ac_id, field, value))
    elif case == "busy":
        proc = _busy(root, seen)
    else:
        proc = _seamed(root, case, seen)
    seen["proc"] = proc
    return seen


def _seamed(root: Path, case: str, seen: dict) -> subprocess.CompletedProcess:
    args = set_args("ACS-200e", "work_status", "in_progress")
    if case == "changed_after_read":
        specs = [bypass_spec("after_read", "readiness: approved", "readiness: reviewed")]
    elif case == "candidate_check":
        specs = [{"seam": "candidate_hook", "kind": "change_title"}]
    elif case == "failed_write":
        specs = [{"seam": "create_temp_copy", "kind": "eacces"}]
        if os.geteuid() != 0:
            return _unwritable_directory(root, seen, args)
    else:
        specs = [{"seam": "stage_hook", "kind": "raise", "stage": "after_read"}]
    return seam_run(root, specs, *args)


def _unwritable_directory(root: Path, seen: dict, args: list[str]) -> subprocess.CompletedProcess:
    directory = seen["paths"]["ACS-200e"].parent
    directory.chmod(0o555)
    try:
        return run_cli(root, *args)
    finally:
        directory.chmod(0o755)


def _busy(root: Path, seen: dict) -> subprocess.CompletedProcess:
    """A paused at after_read holds the record; B waits 1 s and answers; A is then released."""
    marker, release = root / "a.marker", root / "a.release"
    a_proc = seam_start(root, [block_spec("after_read", marker, release)], *set_args("ACS-200e", "work_status", "in_progress"))
    wait_for_marker(a_proc, marker)
    seen["bytes_while_blocked"] = seen["paths"]["ACS-200e"].read_bytes()
    b_proc = run_cli(root, *set_args("ACS-200e", "readiness", "reviewed", "--wait-limit", "1"))
    seen["bytes_after_busy"] = seen["paths"]["ACS-200e"].read_bytes()
    release.write_text("go", encoding="utf-8")
    seen["a_out"], seen["a_err"] = a_proc.communicate(timeout=60)
    seen["a_code"] = a_proc.returncode
    seen["bytes_after_a"] = seen["paths"]["ACS-200e"].read_bytes()
    return b_proc


def answer_and_streams(seen: dict) -> tuple[dict, subprocess.CompletedProcess]:
    """Return (the one strict JSON answer on stdout, the process) of a run_case result."""
    proc = seen["proc"]
    return strict_json(proc.stdout), proc


__all__ = [
    "AC_RECORD_CLI", "CASES", "EXPECTED", "NAMES", "SUCCESS", "answer_and_streams", "answer_of", "block_spec",
    "bypass_spec", "cut_off", "duplicate_work_status_line", "expected_exit", "make_repo", "restore_original_spec",
    "run_case", "seam_run", "seam_start", "strict_json",
]
