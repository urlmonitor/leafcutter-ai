"""
MODULE: unit_tests/ac_store/ac_record_seam_runner_1800d.py
GOAL: Test-owned runner (never deployed) for the ACS-1800d tests. It runs the REAL ac_record
    command after pointing the authority module's key seam at a temporary key file.
BUSINESS CONTEXT: The request path stays free of any key switch; the seam is assigned here,
    in the child, from a JSON spec in argv[1]; argv[2:] is the command's own argv.

Spec entries (JSON list of objects):
  {"seam": "answer_key_path", "path": "<key file>"}   _ac_record_authority.answer_key_path returns it
  {"seam": "utc_now", "iso": "<ISO 8601 instant>"}    _ac_record_authority.utc_now returns it
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts" / "ac_store"))

import _ac_record_authority as authority  # noqa: E402  (absent until ACS-1800d-1 is built)
import ac_record  # noqa: E402


def _install(spec: dict) -> None:
    if spec["seam"] == "answer_key_path":
        key_file = Path(spec["path"])
        authority.answer_key_path = lambda: key_file
    elif spec["seam"] == "utc_now":
        instant = datetime.fromisoformat(spec["iso"])
        authority.utc_now = lambda: instant
    else:
        sys.stderr.write(f"unknown seam {spec['seam']}\n")
        sys.exit(64)


def run() -> int:
    for spec in json.loads(sys.argv[1]):
        _install(spec)
    return ac_record.main(sys.argv[2:])


if __name__ == "__main__":
    sys.exit(run())
