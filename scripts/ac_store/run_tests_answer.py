#!/usr/bin/env python3
"""
MODULE: scripts/ac_store/run_tests_answer.py
GOAL: The one shared reader every graph step uses to call the test-run step and read
    its answer; an unreadable reply is an error, never an empty list of failures
    (TQ-700g-3).
BUSINESS CONTEXT: Catalog defect 2: a malformed post-merge reply fell back to
    ``failing_tests: []`` and triage answered "blocks finalization: false". Here a reply
    that cannot be read as the step's one JSON answer gives outcome ``error`` with reason
    ``answer_unreadable`` and the raw text; the failing-list and per-test fields are
    absent, so no consumer can read the result as "nothing failed".
ARCHITECTURE: ``read_answer(reply_text)`` is pure. ``call_step(args)`` runs run_tests.py
    as a subprocess with an argument list and no shell (never via an agent or
    shell-runner) and reads its standard output through ``read_answer``. As a command it
    reads one reply from standard input and prints the result as one JSON object.
    Outcome and reason are validated against the step's closed vocabularies
    (``_rt_outcomes.OUTCOMES`` / ``REASONS``); an unknown value is unreadable.
    Registered in AC_STORE_DEPLOY_MAP (scripts/build_phases_ac_store.py).
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from _rt_outcomes import EXIT_STATUS, OUTCOMES, REASONS, TEST_OUTCOMES  # noqa: E402

logger = logging.getLogger("run_tests_answer")
UNREADABLE_REASON = "answer_unreadable"
_STEP = _HERE / "run_tests.py"


def _unreadable(reply_text: object) -> dict:
    """The error result: outcome, reason and raw text only; no failing/per-test fields."""
    return {"outcome": "error", "reason": UNREADABLE_REASON, "raw_reply": reply_text}


def _is_valid(answer: object) -> bool:
    """True when *answer* has a closed-vocabulary outcome/reason and typed test entries."""
    if not isinstance(answer, dict) or answer.get("outcome") not in OUTCOMES:
        return False
    reason = answer.get("reason")
    if reason is not None and reason not in REASONS:
        return False
    tests = answer.get("tests")
    if not isinstance(tests, list):
        return False
    return all(isinstance(t, dict) and t.get("outcome") in TEST_OUTCOMES for t in tests)


def read_answer(reply_text: str) -> dict:
    """Read the step's reply; unreadable replies give error/answer_unreadable + raw text."""
    if not isinstance(reply_text, str) or not reply_text.strip():
        return _unreadable(reply_text)
    try:
        answer = json.loads(reply_text)
    except ValueError:
        return _unreadable(reply_text)
    if not _is_valid(answer):
        return _unreadable(reply_text)
    return answer


def call_step(args: list[str], timeout: float | None = None) -> dict:
    """Run run_tests.py with an argument list (no shell) and read its answer."""
    try:
        proc = subprocess.run(
            [sys.executable, str(_STEP), *args], capture_output=True, text=True,
            timeout=timeout, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("test-run step could not be called: %s", exc)
        return _unreadable("")
    return read_answer(proc.stdout)


def main() -> int:
    """Read one reply from standard input; print the result as one JSON object."""
    result = read_answer(sys.stdin.read())
    print(json.dumps(result))
    return EXIT_STATUS[result["outcome"]]


if __name__ == "__main__":
    sys.exit(main())
