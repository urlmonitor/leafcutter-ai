# criterion: DK-900b-1-xi
"""
MODULE: scripts/build_orchestration/_existing_tests_plugin.py
GOAL: A pytest plugin that starts no test after a given time and writes down the file of each test it
    left out, so the results so far are kept.
BUSINESS CONTEXT: DK-900b-1-xi. Ending pytest from outside loses every result of the run; skipping the
    tests that come after the time keeps them, and the file written here names what was not run.
ARCHITECTURE: ``pytest_runtest_setup`` (tryfirst) compares the clock with the absolute time in
    ``EXISTING_TESTS_DEADLINE``; later it appends the test's file to the file named by
    ``EXISTING_TESTS_LEFT_OUT`` and skips the test. Without the deadline it does nothing.
    The two names are repeated in existing_tests.py, which must not import pytest.
"""

from __future__ import annotations

import os
import sys
import time

import pytest

DEADLINE_ENV = "EXISTING_TESTS_DEADLINE"  # DK-900b-1-xi
LEFT_OUT_ENV = "EXISTING_TESTS_LEFT_OUT"


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item) -> None:
    """Skip *item*, and write down its file, once the time is over."""
    deadline = os.environ.get(DEADLINE_ENV)
    if not deadline or time.time() < float(deadline):
        return
    target = os.environ.get(LEFT_OUT_ENV)
    if target:
        try:
            with open(target, "a", encoding="utf-8") as handle:
                handle.write(item.nodeid.split("::", 1)[0].replace("\\", "/") + "\n")
        except OSError as exc:
            print(f"[existing-tests] cannot write the left-out file: {exc}", file=sys.stderr)
            raise
    pytest.skip("existing-tests time limit reached")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [python-coder]: New. Tests after the limit are skipped and their files written down. (#DK-900b-1-xi)
# ====================================================================
