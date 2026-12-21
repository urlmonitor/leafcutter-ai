"""
MODULE: scripts/ac_store/_rt_outcomes.py
GOAL: The ONE place that defines the test-run step's closed vocabularies and
    decides a run's outcome from its per-test outcomes and the session's end
    state (TQ-700e-1).
BUSINESS CONTEXT: Every part of the product that runs tests used to answer for
    itself, and a run that checked nothing could read as a pass. Here a run ends
    in exactly one of passed, failed, error or incomplete, a reason is always
    given unless it passed, and a selection that found no tests is an error
    (reason empty_selection), never a pass.
ARCHITECTURE: Pure functions and constants, no I/O and no sibling imports, so
    the same file is imported by the step (run_tests.py) and, copied next to
    the pytest plugin, by the plugin running inside the test process.
    ``compute_run_outcome`` is the only code path that sets a run outcome;
    precedence is incomplete, then error, then failed, then passed.
    Registered in AC_STORE_DEPLOY_MAP (scripts/build_phases_ac_store.py).
"""

from __future__ import annotations

OUTCOMES = ("passed", "failed", "error", "incomplete")
EXIT_STATUS = {"passed": 0, "failed": 1, "error": 2, "incomplete": 3}

TEST_OUTCOMES = (
    "passed", "failed", "error", "xfailed", "xpassed", "skipped", "not-run", "known_failing",
)
# Per-test outcomes that count as "reached a result" (TQ-700e-1 table).
RESULT_OUTCOMES = frozenset({"passed", "failed", "xfailed", "xpassed", "known_failing"})

# Reasons the step itself gives; pytest's own exit codes 3 and 4 keep their own names.
REASONS = (
    "empty_selection", "nothing_ran", "requested_test_not_collected", "collection_error",
    "test_error",
    "test_failed", "timeout", "interrupted", "killed", "internal_error", "usage_error",
    "results_unavailable", "exit_code_unexplained", "request_invalid", "ac_store_unreadable",
    "step_internal_error",
)

KNOWN_FAILING_PREFIX = "known failing"
_PYTEST_EXIT_CODES = frozenset({0, 1, 2, 3, 4, 5})


def fold_test_outcome(reports: list[tuple[str, str, str | None]]) -> str:
    """Reduce one test's reports to its per-test outcome.

    Args:
        reports: ``(when, outcome, wasxfail)`` per pytest report of the test, where ``when`` is
            setup / call / teardown / collect, ``outcome`` is passed / failed / skipped and
            ``wasxfail`` is the xfail reason (or None).

    Returns:
        One of :data:`TEST_OUTCOMES`; ``error`` outranks ``failed``.
    """
    if any(outcome == "failed" and when != "call" for when, outcome, _ in reports):
        return "error"
    if any(outcome == "failed" for _, outcome, _ in reports):
        return "failed"
    calls = [r for r in reports if r[0] == "call"]
    if calls:
        _, outcome, wasxfail = calls[-1]
        if wasxfail is None:
            return "skipped" if outcome == "skipped" else "passed"
        if outcome == "passed":
            return "xpassed"
        return "known_failing" if wasxfail.startswith(KNOWN_FAILING_PREFIX) else "xfailed"
    if any(outcome == "skipped" for _, outcome, _ in reports):
        return "skipped"
    return "not-run"


def _decide_error(exit_code: int | None, outcomes: list[str], missing: bool,
                  collection_error: bool = False) -> str | None:
    """Return the reason for an error outcome, or None when the run is not an error."""
    if missing:
        return "requested_test_not_collected"
    if exit_code == 3:
        return "internal_error"
    if exit_code == 4:
        return "usage_error"
    if collection_error:
        return "collection_error"
    if "error" in outcomes:
        return "test_error"
    return None


def compute_run_outcome(
    outcomes: list[str],
    *,
    completed: bool,
    exit_code: int | None,
    collected: int,
    missing_requested: bool = False,
    incomplete_reason: str = "timeout",
    collection_error: bool = False,
) -> tuple[str, str | None]:
    """Decide the run outcome and reason; the only place a run outcome is set.

    Args:
        outcomes: Per-test outcomes the run reported.
        completed: False when the session was cut short (timeout or killed).
        exit_code: pytest's exit code, or None when no session produced one.
        collected: Number of tests the session collected.
        missing_requested: True when a requested node id was not collected.
        incomplete_reason: Reason used when ``completed`` is False.
        collection_error: True when a test file failed to collect (reason collection_error).

    Returns:
        ``(outcome, reason)``; reason is None only for ``passed``.
    """
    if not completed:
        return "incomplete", incomplete_reason
    if exit_code is not None and exit_code not in _PYTEST_EXIT_CODES:
        return "incomplete", "killed"
    reason = _decide_error(exit_code, outcomes, missing_requested, collection_error)
    if reason is None and exit_code == 2 and "error" not in outcomes:
        return "incomplete", "interrupted"
    if reason is not None:
        return "error", reason
    if "failed" in outcomes:
        return "failed", "test_failed"
    if not any(o in RESULT_OUTCOMES for o in outcomes):
        return "error", "empty_selection" if collected == 0 else "nothing_ran"
    if exit_code == 1:
        return "error", "exit_code_unexplained"
    return "passed", None
