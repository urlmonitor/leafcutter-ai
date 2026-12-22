"""
MODULE: known_failing_tests
GOAL: A pytest plugin that lets a failing test named on an explicit allowlist
    (``config/known_failing_tests.yaml``) stop blocking the run, while the
    allowlist itself cannot rot: expired, incomplete, or now-passing entries
    fail the run.
BUSINESS CONTEXT: TQ-100d / TQ-100d-1 (-i, -ii, -iii). A tolerated pre-existing
    failure must carry a ticket and an expiry, expire on its own, and be removed
    once the test recovers, so the allowlist never becomes a permanent dumping
    ground that erodes the test gate. Building this module also supplies the
    previously missing ``known_failing_tests`` import (TQ-100a cross-link).
ARCHITECTURE: Registered in pytest.ini ``addopts`` via
    ``-p scripts.ac_store.known_failing_tests``. ``--known-failing-allowlist``
    overrides the default ``config/known_failing_tests.yaml``. Entries are
    validated before any exemption is applied; an unreadable file exempts
    nothing (fail-safe strict, logged at WARNING). A valid, unexpired entry
    converts a failed report of its exact node id to an expected failure.
    Verdicts compare calendar dates only, so they are stable across time of day
    and independent of test ordering (pytest-randomly safe).
"""

from __future__ import annotations

import datetime
import logging
from pathlib import Path

import pytest
import yaml

logger = logging.getLogger(__name__)

DEFAULT_ALLOWLIST = Path("config") / "known_failing_tests.yaml"
REQUIRED_FIELDS = ("ticket_ref", "expiry")
KNOWN_REF_PROPERTY = "known_failing_ticket_ref"
KNOWN_EXPIRY_PROPERTY = "known_failing_expiry"
_STATE_KEY = "known_failing_state"
_STATE_HOLDER: dict = {}


def pytest_addoption(parser):
    """Register the ``--known-failing-allowlist`` option."""
    parser.addoption(
        "--known-failing-allowlist",
        action="store",
        default=None,
        help="Path to the known-failing-tests allowlist YAML.",
    )


def parse_expiry(value) -> datetime.date | None:
    """Return the ISO date for ``value`` or None when it is not a valid date."""
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    if isinstance(value, str):
        try:
            return datetime.date.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


def load_entries(path: Path, explicit: bool) -> tuple[list, list[str]]:
    """Read the raw entries from ``path``; return (entries, warning messages).

    A missing default file is an empty allowlist; an unreadable or malformed
    file yields no entries plus a warning, so nothing is ever exempted.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return [], ([f"allowlist {path} not found; nothing exempted"] if explicit else [])
    except OSError as exc:
        return [], [f"allowlist {path} unreadable ({exc}); nothing exempted"]
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return [], [f"allowlist {path} is malformed YAML ({exc}); nothing exempted"]
    entries = (data or {}).get("entries") if isinstance(data, dict) else None
    if entries is None and not data:
        return [], []
    if not isinstance(entries, list):
        return [], [f"allowlist {path} has no 'entries' list; nothing exempted"]
    return entries, []


def classify_entry(entry, today: datetime.date) -> tuple[str, str]:
    """Return (status, detail) for one entry: valid, invalid, or expired."""
    if not isinstance(entry, dict) or not entry.get("test"):
        return "invalid", f"entry {entry!r} has no 'test' id"
    test = entry["test"]
    missing = [f for f in REQUIRED_FIELDS if not entry.get(f)]
    expiry = parse_expiry(entry.get("expiry"))
    if expiry is None and "expiry" not in missing:
        missing.append("expiry")
    if missing or expiry is None:  # expiry None always lands in missing; the test narrows the type
        return "invalid", f"entry {test} rejected: missing/invalid required field(s) {', '.join(missing)}"
    if expiry < today:
        return "expired", f"entry {test} expired: expiry {expiry.isoformat()} has passed (ticket {entry['ticket_ref']})"
    return "valid", ""


class AllowlistState:
    """Validated allowlist plus the per-test outcomes observed during the run."""

    def __init__(self, entries: list, warnings: list[str], today: datetime.date):
        self.warnings = list(warnings)
        self.violations: list[str] = []
        self.exempt: dict[str, dict] = {}
        self.failed: set[str] = set()
        self.passed: set[str] = set()
        for entry in entries:
            status, detail = classify_entry(entry, today)
            if status == "valid":
                self.exempt[entry["test"]] = entry
            else:
                self.violations.append(detail)

    def stale_violations(self) -> list[str]:
        """Flag valid entries whose test passed this run and must be removed."""
        return [
            f"entry {test} is now passing: remove this stale exemption (ticket {e['ticket_ref']})"
            for test, e in self.exempt.items()
            if test in self.passed and test not in self.failed
        ]


def pytest_configure(config):
    """Load and validate the allowlist once per session."""
    option = config.getoption("--known-failing-allowlist")
    path = Path(option) if option else Path(str(config.rootpath)) / DEFAULT_ALLOWLIST
    entries, warnings = load_entries(path, explicit=option is not None)
    for message in warnings:
        logger.warning(message)
    state = AllowlistState(entries, warnings, datetime.date.today())
    setattr(config, _STATE_KEY, state)
    _STATE_HOLDER["state"] = state


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Turn a failed call phase of an exempted test into an xfail.

    Setup and teardown errors are never exempted: a fixture error is not the
    tolerated test failure, so it still fails the run. Outcome recording lives
    in ``pytest_runtest_logreport`` so it also runs on the xdist controller.
    """
    outcome = yield
    state = getattr(item.config, _STATE_KEY, None)
    report = outcome.get_result()
    if state is None or not report.failed or report.when != "call":
        return
    entry = state.exempt.get(item.nodeid)
    if entry is not None:
        report.outcome = "skipped"
        report.wasxfail = f"known failing, ticket {entry['ticket_ref']}"
        # The entry's own facts travel with the report (also across an xdist worker boundary)
        # so the test-run step can state them beside the verbatim failure (TQ-700c-4).
        expiry = parse_expiry(entry.get("expiry"))
        report.user_properties.append((KNOWN_REF_PROPERTY, str(entry["ticket_ref"])))
        report.user_properties.append((KNOWN_EXPIRY_PROPERTY, expiry.isoformat() if expiry else ""))


def pytest_runtest_logreport(report):
    """Record outcomes where the session ends (the xdist controller or a plain run)."""
    state = _STATE_HOLDER.get("state")
    if state is None:
        return
    if report.failed:
        state.failed.add(report.nodeid)
    elif report.when == "call" and report.passed:
        state.passed.add(report.nodeid)


def pytest_sessionfinish(session, exitstatus):
    """Fail the run when the allowlist has any violation (never on an xdist worker)."""
    state = getattr(session.config, _STATE_KEY, None)
    if state is None or hasattr(session.config, "workerinput"):
        return
    state.violations.extend(state.stale_violations())
    if state.violations and session.exitstatus == pytest.ExitCode.OK:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """Print the allowlist warnings and violations."""
    state = getattr(config, _STATE_KEY, None)
    if state is None or not (state.warnings or state.violations):
        return
    terminalreporter.section("known-failing allowlist")
    for message in state.warnings:
        terminalreporter.write_line(f"KNOWN-FAILING ALLOWLIST WARNING: {message}")
    for message in state.violations:
        terminalreporter.write_line(f"KNOWN-FAILING ALLOWLIST VIOLATION: {message}")
