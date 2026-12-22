"""
MODULE: unit_tests/ac_store/ac_record_seam_runner.py
GOAL: Test-owned runner (never deployed) that runs the REAL ac_record command in a
    child process after installing in-process fault / pause seams on
    scripts/ac_store/_ac_record_guard.py (ACS-1800b-1, -1-i, -2, -3).
BUSINESS CONTEXT: The request path must stay free of any fault switch, so the seams
    are assigned here, in the child, from a JSON spec in argv[1]; argv[2:] is the
    command's own argv.  Exit status is ac_record.main(argv).

Spec entries (JSON list of objects):
  {"seam": "create_temp_copy", "kind": "eacces"}
  {"seam": "write_all", "kind": "efbig_prefix"}
  {"seam": "replace_record", "kind": "oserror"}
  {"seam": "stage_hook", "kind": "block", "stage": S, "marker": path, "release": path|null}
  {"seam": "stage_hook", "kind": "bypass", "stage": S, "find": text, "replace": text}
  {"seam": "candidate_hook", "kind": "cut_off", "key": "amended_by"}
  {"seam": "candidate_hook", "kind": "change_title"}
"""
from __future__ import annotations

import errno
import json
import os
import re
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts" / "ac_store"))

import _ac_record_guard as guard  # noqa: E402  (absent until ACS-1800b-1 is built)
import ac_record  # noqa: E402


def _install(spec: dict) -> None:
    seam, kind = spec["seam"], spec["kind"]
    if seam == "create_temp_copy":
        def create_temp_copy(record_path):
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(record_path))
        guard.create_temp_copy = create_temp_copy
    elif seam == "write_all":
        def write_all(fd, data):
            os.write(fd, data[: max(1, len(data) // 2)])
            raise OSError(errno.EFBIG, os.strerror(errno.EFBIG))
        guard.write_all = write_all
    elif seam == "replace_record":
        def replace_record(temp_path, record_path):
            raise OSError(errno.EIO, "injected rename failure")
        guard.replace_record = replace_record
    elif seam == "stage_hook":
        guard.STAGE_HOOK = _stage_hook(spec)
    elif seam == "candidate_hook":
        guard.CANDIDATE_HOOK = _candidate_hook(spec)
    else:
        sys.stderr.write(f"unknown seam {seam} / {kind}\n")
        sys.exit(64)


def _stage_hook(spec: dict):
    def hook(stage, record_path):
        if stage != spec["stage"]:
            return
        if spec["kind"] == "block":
            Path(spec["marker"]).write_text(stage, encoding="utf-8")
            release = spec.get("release")
            while release is None or not Path(release).exists():
                time.sleep(0.02)
        elif spec["kind"] == "bypass":
            data = Path(record_path).read_bytes()
            Path(record_path).write_bytes(data.replace(spec["find"].encode(), spec["replace"].encode(), 1))
    return hook


def _candidate_hook(spec: dict):
    def hook(candidate: bytes) -> bytes:
        if spec["kind"] == "cut_off":
            at = candidate.index(f"\n{spec['key']}:".encode()) + len(spec["key"]) + 2
            return candidate[:at] + b'\n- {"cut off here'
        return re.sub(rb"(?m)^title:[^\r\n]*", b'title: "tampered title"', candidate, count=1)
    return hook


def run() -> int:
    for spec in json.loads(sys.argv[1]):
        _install(spec)
    return ac_record.main(sys.argv[2:])


if __name__ == "__main__":
    sys.exit(run())
