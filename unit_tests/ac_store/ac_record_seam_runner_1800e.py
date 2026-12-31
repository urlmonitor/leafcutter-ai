"""
MODULE: unit_tests/ac_store/ac_record_seam_runner_1800e.py
GOAL: Test-owned runner (never deployed) that runs the REAL ac_record command in a child
    process after installing a seam on ``_ac_record_done.start_oracle_child`` (ACS-1800e-1, -2).
BUSINESS CONTEXT: The request path must stay free of any fault switch, so the seam is
    assigned here, in the child, from a JSON spec in argv[1]; argv[2:] is the command's own argv.
    Exit status is ac_record.main(argv).

Spec entries (JSON list of objects):
  {"kind": "record", "log": path}      append one JSON line {"argv": [...], "cwd": str} per call, then call the real launcher
  {"kind": "canned", "returncode": N, "stdout": text}   return that CompletedProcess without starting a process
  {"kind": "fail_if_called"}           raise AssertionError if the launcher is ever called

If ``_ac_record_done`` does not exist yet the seam is skipped and the real writer runs
unseamed, so a test fails on its own assertion (the writer landed done without asking the oracle)
rather than on an import error that says nothing about behaviour.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts" / "ac_store"))

import ac_record  # noqa: E402

try:
    import _ac_record_done as done_module  # noqa: E402
except ImportError:
    done_module = None


def _install(spec: dict) -> None:
    if done_module is None:
        return
    real = done_module.start_oracle_child
    kind = spec["kind"]

    def launcher(argv, **kwargs):
        if kind == "fail_if_called":
            message = "the oracle launcher must not be called"
            raise AssertionError(message)
        if kind == "canned":
            return subprocess.CompletedProcess(argv, spec["returncode"], stdout=spec["stdout"], stderr="")
        with open(spec["log"], "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"argv": list(argv), "cwd": str(kwargs.get("cwd", ""))}) + "\n")
        return real(argv, **kwargs)

    done_module.start_oracle_child = launcher


def run() -> int:
    for spec in json.loads(sys.argv[1]):
        _install(spec)
    return ac_record.main(sys.argv[2:])


if __name__ == "__main__":
    sys.exit(run())
