"""
MODULE: unit_tests/ac_store/ac_record_seam_runner_1800e_1i.py
GOAL: Test-owned runner (never deployed) that runs the REAL ac_record command in a child
    process with the oracle rigged to fail the run (ACS-1800e-1-i).
BUSINESS CONTEXT: The fault "any call to the done-proof check fails the test run" is
    installed by replacing ``_ac_record_done.start_oracle_child`` (the writer's only
    process launcher) with a recorder that raises AssertionError, and by wrapping
    ``_ac_record_done.obtain_verdict`` to count its calls.  On exit the runner writes one
    JSON object to argv[1]: the two call counts and whether ``done_proof`` was imported
    into the writer's own process.  argv[2:] is the command's own argv; the exit status is
    ac_record.main(argv).

Unlike ac_record_seam_runner_1800e.py this runner fails loudly (raises) when
``_ac_record_done`` is missing, because a count of zero on a module that is absent proves nothing.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts" / "ac_store"))

import _ac_record_done as done_module  # noqa: E402
import ac_record  # noqa: E402

COUNTS = {"launcher_calls": 0, "verdict_calls": 0}


def _rig() -> None:
    real_obtain = done_module.obtain_verdict

    def launcher(argv, **kwargs):
        COUNTS["launcher_calls"] += 1
        message = "the oracle launcher must not be called"
        raise AssertionError(message)

    def counting_obtain(*args, **kwargs):
        COUNTS["verdict_calls"] += 1
        return real_obtain(*args, **kwargs)

    done_module.start_oracle_child = launcher
    done_module.obtain_verdict = counting_obtain


def run() -> int:
    log = Path(sys.argv[1])
    _rig()
    try:
        return ac_record.main(sys.argv[2:])
    finally:
        log.write_text(json.dumps({**COUNTS, "done_proof_imported": "done_proof" in sys.modules}), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(run())
