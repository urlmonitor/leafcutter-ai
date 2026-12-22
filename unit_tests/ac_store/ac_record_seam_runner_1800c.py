"""
MODULE: unit_tests/ac_store/ac_record_seam_runner_1800c.py
GOAL: Test-owned runner (never deployed) for the ACS-1800c tests. It runs the REAL ac_record
    command after installing the seams of ac_record_seam_runner.py plus the extra fault kinds
    the honest-answer contract needs (ACS-1800c-1, -1-i, -2, -2-i).
BUSINESS CONTEXT: The request path stays free of any fault switch; seams are assigned here,
    in the child, from a JSON spec in argv[1]; argv[2:] is the command's own argv.

Extra spec entries (everything of ac_record_seam_runner.py still works):
  {"seam": "replace_record", "kind": "restore_original"}   swap for real, then put the original bytes back
  {"seam": "stage_hook", "kind": "bypass_snapshot", "stage": S, "find": a, "replace": b, "snapshot": path}
        a tool that bypasses the writer edits the file, then the bytes it left are copied to *snapshot*
  {"seam": "stage_hook", "kind": "raise", "stage": S}      raise RuntimeError at the stage
  {"seam": "read_record", "kind": "block_after_swap", "marker": path, "release": path}
        the read-back (first read after the swap) writes *marker*, then waits until *release* exists
  {"seam": "deny_read", "name": "ACS-200e.yaml"}           Path.read_bytes of that file name raises PermissionError
"""
from __future__ import annotations

import errno
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ac_record_seam_runner as base  # noqa: E402

guard = base.guard


class InjectedFault(RuntimeError):
    """The unexpected error the internal-error case injects (ACS-1800c-2)."""


def _restore_original() -> None:
    real = guard.replace_record

    def replace_record(temp_path, record_path):
        original = Path(record_path).read_bytes()
        real(temp_path, record_path)
        Path(record_path).write_bytes(original)

    guard.replace_record = replace_record


def _extra_stage_hook(spec: dict):
    def hook(stage, record_path):
        if stage != spec["stage"]:
            return
        if spec["kind"] == "raise":
            raise InjectedFault
        data = Path(record_path).read_bytes()
        Path(record_path).write_bytes(data.replace(spec["find"].encode(), spec["replace"].encode(), 1))
        Path(spec["snapshot"]).write_bytes(Path(record_path).read_bytes())

    return hook


def _deny_read(name: str) -> None:
    real = Path.read_bytes

    def read_bytes(self):
        if self.name == name:
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(self))
        return real(self)

    setattr(Path, "read_bytes", read_bytes)


def _read_fails_after_swap() -> None:
    """Reading the record raises OSError once the swap has happened (the read-back cannot be done)."""
    state = {"swapped": False}
    real_read = guard.read_record_bytes

    def hook(stage, record_path):
        if stage == guard.STAGE_AFTER_SWAP:
            state["swapped"] = True

    def read_record_bytes(path):
        if state["swapped"]:
            raise OSError(errno.EIO, "injected read failure after the swap", str(path))
        return real_read(path)

    guard.STAGE_HOOK = hook
    guard.read_record_bytes = read_record_bytes


def _block_read_after_swap(spec: dict) -> None:
    """The first record read after the real swap (the read-back) writes *marker*, then waits for *release*."""
    state = {"swapped": False, "blocked": False}
    real_replace = guard.replace_record
    real_read = guard.read_record_bytes

    def replace_record(temp_path, record_path):
        real_replace(temp_path, record_path)
        state["swapped"] = True

    def read_record_bytes(path):
        if state["swapped"] and not state["blocked"]:
            state["blocked"] = True
            Path(spec["marker"]).write_text("read_back", encoding="utf-8")
            while not Path(spec["release"]).exists():
                time.sleep(0.02)
        return real_read(path)

    guard.replace_record = replace_record
    guard.read_record_bytes = read_record_bytes


def _install(spec: dict) -> None:
    if spec["seam"] == "read_record" and spec["kind"] == "block_after_swap":
        _block_read_after_swap(spec)
    elif spec["seam"] == "read_record" and spec["kind"] == "oserror_after_swap":
        _read_fails_after_swap()
    elif spec["seam"] == "replace_record" and spec["kind"] == "restore_original":
        _restore_original()
    elif spec["seam"] == "stage_hook" and spec["kind"] in ("bypass_snapshot", "raise"):
        guard.STAGE_HOOK = _extra_stage_hook(spec)
    elif spec["seam"] == "deny_read":
        _deny_read(spec["name"])
    else:
        base._install(spec)


def run() -> int:
    for spec in json.loads(sys.argv[1]):
        _install(spec)
    return base.ac_record.main(sys.argv[2:])


if __name__ == "__main__":
    sys.exit(run())
