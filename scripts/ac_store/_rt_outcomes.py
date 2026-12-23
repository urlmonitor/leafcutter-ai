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

import re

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
    "step_internal_error", "project_package_not_importable", "test_interpreter_unusable",
)

KNOWN_FAILING_PREFIX = "known failing"
_PYTEST_EXIT_CODES = frozenset({0, 1, 2, 3, 4, 5})


def normalise_nodeid(nodeid: str, roots: list[str | None]) -> str:
    """The rootdir-relative form of *nodeid* (TQ-700b-3): the one definition, applied everywhere.

    Only the file part is touched: a leading ``./`` or an absolute prefix equal to one of *roots*
    is removed. The part after the first ``::`` (parametrised case ids with spaces or non-ASCII
    characters) is preserved exactly as pytest named it.
    """
    path, sep, tail = nodeid.partition("::")
    for root in roots:
        prefix = (root or "").rstrip("/") + "/"
        if len(prefix) > 1 and path.startswith(prefix):
            path = path[len(prefix):]
            break
    return (path[2:] if path.startswith("./") else path) + sep + tail


def rebase_nodeid(nodeid: str, prefix: str) -> str:
    """*nodeid* (relative to the directory pytest ran in) made relative to the checkout.

    *prefix* is the posix path from the checkout to the directory pytest ran in; "" or "." means
    they are the same directory and the id is returned unchanged.
    """
    if prefix in ("", "."):
        return nodeid
    return f"{prefix.rstrip('/')}/{nodeid}"


def count_outcomes(outcomes: list[str]) -> dict:
    """Count per-test outcomes, one key per member of :data:`TEST_OUTCOMES` (TQ-700c-2).

    The counts are a tally only; they carry no red or green verdict.
    """
    return {name: sum(1 for o in outcomes if o == name) for name in TEST_OUTCOMES}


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


# The ONE definition of an absence failure (TQ-500f-3-i, shared with verify_red_baseline through
# done_proof_kind_support): an import, name or attribute lookup error raised before any code
# under test ran. Any other exception type is an assertion failure.
ABSENCE_EXCEPTION_TYPES = frozenset(
    {"ImportError", "ModuleNotFoundError", "AttributeError", "NameError"}
)


def classify_failure_kind(exception_type: str | None) -> str:
    """Classify an observed exception class name as ``absence`` or ``assertion`` (TQ-700e-4)."""
    return "absence" if exception_type in ABSENCE_EXCEPTION_TYPES else "assertion"


def _kind_of(outcome: str, never_ran: bool, exc_type: str | None) -> str | None:
    """Per-test kind read from the run: None when passed, not-run when the body never ran."""
    if outcome in ("passed", "xpassed"):
        return None
    if never_ran or outcome in ("skipped", "not-run"):
        return "not-run"
    return classify_failure_kind(exc_type)


NOT_IN_STORE = "not_in_store"


def attach_work_status(tests: list[dict], statuses: dict[str, str]) -> None:
    """Turn each test's covers ids into ``{ac_id, work_status}`` items, in place (TQ-700c-3, -i).

    The status is the store's own, as read once for the run; an id the store does not hold is
    listed with :data:`NOT_IN_STORE`, never dropped and never given a defaulted status. The
    test's outcome is not read or changed here.
    """
    for test in tests:
        ids = list(dict.fromkeys(i["ac_id"] if isinstance(i, dict) else i
                                 for i in test.get("covers") or []))
        test["covers"] = [{"ac_id": ac_id, "work_status": statuses.get(ac_id, NOT_IN_STORE)}
                          for ac_id in ids]


_NO_META = {"file": None, "function": None, "case_id": None, "covers": []}
_META_KEYS = ("file", "function", "case_id", "covers")
_WORKER_CRASH_RE = re.compile(r"worker '[^']+' crashed")


def _known_facts(outcome: str, listed: dict | None) -> dict:
    """The known-failing list entry's own facts, beside the verbatim failure (TQ-700c-4)."""
    if outcome == "known_failing" and listed:
        return {"expiry": listed.get("expiry"), "ticket_ref": listed.get("ticket_ref")}
    return {}


def _entry(nodeid: str, meta: dict, reports: list, message: str | None,
           exc_type: str | None = None, listed: dict | None = None,
           tail: str | None = None) -> dict:
    """The per-test result entry for one node id (TQ-700e-2, TQ-700e-2-i, TQ-700e-4, TQ-700c-4).

    Every entry carries the same keys; ``traceback_tail`` and ``rerun_command`` are null unless
    the test failed or errored (TQ-700g-2). ``rerun_command`` is filled in by the step.
    """
    known = meta.get(nodeid) or {**_NO_META, "file": nodeid.split("::")[0]}
    outcome = fold_test_outcome(reports)
    # A failed collection report (when == "collect") means no test of the file was reached.
    collect_failed = any(when == "collect" for when, _, _ in reports)
    # A failed setup report means the test body never ran (TQ-700e-3).
    setup_failed = any(when == "setup" and result == "failed" for when, result, _ in reports)
    never_ran = outcome == "not-run" or collect_failed or setup_failed
    entry = {"nodeid": nodeid, **known, "outcome": outcome,
             "kind": _kind_of(outcome, never_ran, exc_type),
             "message": message,
             "traceback_tail": tail if outcome in ("failed", "error") else None,
             "rerun_command": None}
    entry.update(_known_facts(outcome, listed))
    if collect_failed and outcome == "error":
        entry["reason"] = "collection_error"
    # xdist reports a dead worker as a failed report whose phase is "???" (TQ-700e-2-i).
    if (outcome == "error" and message and _WORKER_CRASH_RE.search(message)
            and any(when == "???" for when, _, _ in reports)):
        entry["reason"] = "worker_crashed"
    return entry


def build_results(meta: dict, reports: dict, messages: dict, *,
                  include_unreported: bool = False, exc_types: dict | None = None,
                  known: dict | None = None, tails: dict | None = None) -> dict:
    """Build the structured results from per-test meta, reports and messages.

    Args:
        meta: node id -> file / function / case_id / covers of every collected test.
        reports: node id -> ``(when, outcome, wasxfail)`` reports seen so far.
        messages: node id -> failure or skip message.
        include_unreported: True for a cut-short run, so a collected test that never reported
            is listed as not-run instead of being left out (TQ-700e-2).
        exc_types: node id -> class name of the exception the run observed (TQ-700e-4).
        known: node id -> ``{ticket_ref, expiry}`` of its known-failing list entry (TQ-700c-4).
        tails: node id -> last lines of the failure's traceback, verbatim (TQ-700g-2).

    Returns:
        ``{"tests": [...], "collected": int, "nodeids": [...]}``.
    """
    order = list(reports)
    if include_unreported:
        order = [*meta, *(n for n in reports if n not in meta)]
    seen = exc_types or {}
    listed = known or {}
    cut = tails or {}
    tests = [_entry(n, meta, reports.get(n, []), messages.get(n), seen.get(n), listed.get(n),
                    cut.get(n))
             for n in order]
    return {"tests": tests, "collected": max(len(meta), len(reports)), "nodeids": list(meta)}


def replay_exc_types(events: list[dict]) -> dict:
    """Fold the streamed events into node id -> observed exception class name (TQ-700e-4)."""
    return {e["nodeid"]: e["exc_type"] for e in events
            if e.get("k") == "report" and e.get("nodeid") and e.get("exc_type")}


def replay_known(events: list[dict]) -> dict:
    """Fold the streamed events into node id -> known-failing list facts (TQ-700c-4)."""
    return {e["nodeid"]: e["known"] for e in events
            if e.get("k") == "report" and e.get("nodeid") and e.get("known")}


def replay_tails(events: list[dict]) -> dict:
    """Fold the streamed events into node id -> traceback tail (TQ-700g-2)."""
    return {e["nodeid"]: e["traceback_tail"] for e in events
            if e.get("k") == "report" and e.get("nodeid") and e.get("traceback_tail")}


def replay_events(events: list[dict]) -> tuple[dict, dict, dict]:
    """Fold the plugin's streamed events back into ``(meta, reports, messages)``."""
    meta: dict = {}
    reports: dict = {}
    messages: dict = {}
    for event in events:
        nodeid = event.get("nodeid")
        if event.get("k") == "meta" and nodeid:
            meta[nodeid] = {key: event.get(key) for key in _META_KEYS}
        elif event.get("k") == "report" and nodeid:
            reports.setdefault(nodeid, []).append(
                (event.get("when"), event.get("outcome"), event.get("wasxfail")))
            if event.get("message") is not None:
                messages.setdefault(nodeid, event["message"])
    return meta, reports, messages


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
