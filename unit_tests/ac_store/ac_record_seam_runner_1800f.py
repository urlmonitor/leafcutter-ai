"""
MODULE: unit_tests/ac_store/ac_record_seam_runner_1800f.py
GOAL: Test-owned runner (never deployed) that runs the REAL ac_record command in a child
    process after installing observation / fault seams (ACS-1800f-4).
BUSINESS CONTEXT: The writer must name files for staging but never start git. The observation
    is made in the process that runs the writer: the oracle launcher
    ``_ac_record_done.start_oracle_child`` is wrapped to record every argv, and
    ``subprocess.Popen`` is replaced by a recording subclass so a process started by any module
    the writer imports (for example ac_parent_id) is seen too. Seams are assigned here, in the
    child, from a JSON spec in argv[1]; argv[2:] is the command's own argv. Exit status is
    ac_record.main(argv).

Spec entries (JSON list of objects):
  {"kind": "record_processes", "log": path}   one JSON line {"via": "launcher"|"popen", "argv": [...]} per start
  {"kind": "create_temp_copy_eacces"}         _ac_record_guard.create_temp_copy raises PermissionError(EACCES)
"""
from __future__ import annotations

import errno
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts" / "ac_store"))

import _ac_record_guard as guard  # noqa: E402
import ac_record  # noqa: E402

try:
    import _ac_record_done as done_module  # noqa: E402
except ImportError:
    done_module = None


def _append(log: str, via: str, argv) -> None:
    with open(log, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"via": via, "argv": [str(a) for a in (argv if isinstance(argv, (list, tuple)) else [argv])]}) + "\n")


def _record_processes(log: str) -> None:
    Path(log).touch()

    class RecordingPopen(subprocess.Popen):
        def __init__(self, args, *a, **kw):
            _append(log, "popen", args)
            super().__init__(args, *a, **kw)

    # setattr: replace the module attribute for this process only (a seam runner, never imported by tests).
    setattr(subprocess, "Popen", RecordingPopen)  # noqa: B010
    if done_module is not None:
        real = done_module.start_oracle_child

        def launcher(argv, **kwargs):
            _append(log, "launcher", argv)
            return real(argv, **kwargs)

        done_module.start_oracle_child = launcher


def _install(spec: dict) -> None:
    kind = spec["kind"]
    if kind == "record_processes":
        _record_processes(spec["log"])
    elif kind == "create_temp_copy_eacces":
        def create_temp_copy(record_path):
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(record_path))
        guard.create_temp_copy = create_temp_copy
    else:
        sys.stderr.write(f"unknown seam {kind}\n")
        sys.exit(64)


def run() -> int:
    for spec in json.loads(sys.argv[1]):
        _install(spec)
    return ac_record.main(sys.argv[2:])


if __name__ == "__main__":
    sys.exit(run())
