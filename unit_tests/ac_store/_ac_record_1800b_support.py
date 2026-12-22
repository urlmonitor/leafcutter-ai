"""
MODULE: unit_tests/ac_store/_ac_record_1800b_support.py
GOAL: Shared helpers for the ACS-1800b red tests (atomic replace, candidate check,
    exclusion, already-set).  Builds on _ac_record_support (frozen REAL records).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_support import (  # noqa: E402
    AC_RECORD_CLI,
    REPO_ROOT,
    _env,
    answer_of,
    load,
    one_record,
    run_cli,
)

SEAM_RUNNER = Path(__file__).resolve().parent / "ac_record_seam_runner.py"
NAMES = ["lf", "crlf"]


def seam_cmd(specs: list[dict], *argv: str) -> list[str]:
    """Command line that runs the real command under the seam runner."""
    return [sys.executable, str(SEAM_RUNNER), json.dumps(specs), *argv]


def run_seamed(cwd: Path, specs: list[dict], *argv: str, **kw) -> subprocess.CompletedProcess:
    """Run the real command through the seam runner; wait for it."""
    return subprocess.run(seam_cmd(specs, *argv), cwd=str(cwd), capture_output=True, text=True,
                          timeout=60, check=False, env=_env(), **kw)


def start_seamed(cwd: Path, specs: list[dict], *argv: str) -> subprocess.Popen:
    """Start the real command through the seam runner without waiting."""
    return subprocess.Popen(seam_cmd(specs, *argv), cwd=str(cwd), stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, env=_env())


def set_args(ac_id: str, field: str, value, *extra: str) -> list[str]:
    """argv of a set-field request."""
    return ["set-field", "--id", ac_id, "--field", field, "--value-json", json.dumps(value), *extra]


def add_args(ac_id: str, field: str, item, *extra: str) -> list[str]:
    """argv of an add-item request."""
    return ["add-item", "--id", ac_id, "--field", field, "--item-json", json.dumps(item), *extra]


def answer_from(proc) -> dict:
    """Parse the one JSON answer of a finished seamed process."""
    return answer_of(proc)


def wait_for_marker(proc: subprocess.Popen, marker: Path, timeout: float = 30.0) -> None:
    """Wait until *marker* appears; fail fast with the child's stderr when it exits first."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if marker.exists():
            return
        if proc.poll() is not None:
            _, err = proc.communicate()
            pytest.fail(f"the child exited ({proc.returncode}) before reaching the pause point: {err[-600:]}")
        time.sleep(0.02)
    proc.kill()
    pytest.fail("the pause point was never reached")


def listing(directory: Path) -> list[str]:
    """Sorted os.listdir of *directory*, dotfiles included."""
    return sorted(os.listdir(directory))


def killed_state(tmp_path: Path, name: str):
    """Kill a real writer at before_swap; return (record path, original bytes, leftover names)."""
    path, raw = one_record(tmp_path, "ACS-200e", name)
    marker = tmp_path / "arrived.marker"
    hook = {"seam": "stage_hook", "kind": "block", "stage": "before_swap", "marker": str(marker), "release": None}
    proc = start_seamed(tmp_path, [hook], *set_args("ACS-200e", "work_status", "in_progress"))
    wait_for_marker(proc, marker)
    proc.kill()
    proc.communicate()
    leftovers = [n for n in listing(path.parent) if n != path.name]
    return path, raw, leftovers


def final_loads(path: Path) -> dict:
    """Load the final record bytes as the store loader would; assert a mapping with an id."""
    mapping = load(path.read_bytes())
    assert isinstance(mapping, dict) and mapping.get("id"), "the final file is not a valid record"
    return mapping


__all__ = [
    "AC_RECORD_CLI", "NAMES", "REPO_ROOT", "SEAM_RUNNER", "add_args", "answer_from", "final_loads",
    "killed_state", "listing", "run_cli", "run_seamed", "seam_cmd", "set_args", "start_seamed",
    "wait_for_marker",
]
