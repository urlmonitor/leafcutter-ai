"""
MODULE: scripts/ac_store/_rt_plugin.py
GOAL: A pytest plugin that writes one structured result per test to a JSON file
    named by ``RT_RESULTS_FILE``, so the test-run step never has to read free
    text or the test's own printed output (TQ-700g-1-i).
BUSINESS CONTEXT: A test may print text that looks like the step's answer, and
    pytest's own report is prose. Results taken from this separate channel can
    never be confused with printed output.
ARCHITECTURE: Loaded into the pytest child with ``-p _rt_plugin``; the step
    copies this file and ``_rt_outcomes.py`` into a private temporary directory
    and puts only that directory on PYTHONPATH. Per-test outcomes come from
    ``_rt_outcomes.fold_test_outcome``. The file is written at session finish.
    Registered in AC_STORE_DEPLOY_MAP (scripts/build_phases_ac_store.py).
"""

from __future__ import annotations

import inspect
import json
import logging
import os
import re

import pytest
from _rt_outcomes import fold_test_outcome

_LOG = logging.getLogger("run_tests.plugin")
_COVERS_RE = re.compile(r"(?:#|//)\s*covers:\s*([^\n]+)")
_REPORTS: dict[str, list[tuple[str, str, str | None]]] = {}
_META: dict[str, dict] = {}
_MESSAGES: dict[str, str] = {}


def _covers_of(item) -> list[str]:
    """Every AC id on the covers tag of the test's source (empty when unreadable)."""
    try:
        source = inspect.getsource(item.function)
    except (OSError, TypeError, AttributeError):
        return []
    ids: list[str] = []
    for match in _COVERS_RE.finditer(source):
        ids.extend(t for t in re.split(r"[\s,]+", match.group(1).strip()) if t)
    return ids


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items):
    """Remember file, function, case id and covers for every collected test.

    Runs last so tests the suite's own selection deselected are not counted as collected.
    """
    for item in items:
        callspec = getattr(item, "callspec", None)
        _META[item.nodeid] = {
            "file": item.nodeid.split("::")[0],
            "function": getattr(item, "originalname", None) or item.name,
            "case_id": callspec.id if callspec is not None else None,
            "covers": _covers_of(item),
        }


def _record(report) -> None:
    """Store one report (test phase or collection) under its node id."""
    when = getattr(report, "when", None) or "collect"
    wasxfail = getattr(report, "wasxfail", None)
    _REPORTS.setdefault(report.nodeid, []).append(
        (when, report.outcome, None if wasxfail is None else str(wasxfail)))
    if report.outcome == "failed" and report.nodeid not in _MESSAGES:
        crash = getattr(getattr(report, "longrepr", None), "reprcrash", None)
        _MESSAGES[report.nodeid] = getattr(crash, "message", None) or str(report.longrepr)
    elif report.outcome == "skipped" and wasxfail is None and report.nodeid not in _MESSAGES:
        # A skip's longrepr is (file, line, "Skipped: <reason>"); keep the reason (TQ-700e-1-i).
        longrepr = report.longrepr
        text = longrepr[2] if isinstance(longrepr, tuple) and len(longrepr) == 3 else str(longrepr)
        _MESSAGES[report.nodeid] = text.removeprefix("Skipped: ")


def pytest_runtest_logreport(report):
    """Collect every setup, call and teardown report."""
    _record(report)


def pytest_collectreport(report):
    """Collect failed collection reports so a broken file is an error, not silence."""
    if report.outcome == "failed":
        _record(report)


def pytest_sessionfinish(session, exitstatus):
    """Write the per-test results; never on an xdist worker."""
    path = os.environ.get("RT_RESULTS_FILE")
    if not path or hasattr(session.config, "workerinput"):
        return
    tests = []
    for nodeid, reports in _REPORTS.items():
        meta = _META.get(nodeid, {"file": nodeid.split("::")[0], "function": None,
                                  "case_id": None, "covers": []})
        outcome = fold_test_outcome(reports)
        # A failed collection report (when == "collect") means no test of the file was reached.
        collect_failed = any(when == "collect" for when, _, _ in reports)
        tests.append({"nodeid": nodeid, **meta, "outcome": outcome,
                      "kind": "not-run" if outcome == "not-run" or collect_failed else "assertion",
                      "message": _MESSAGES.get(nodeid)})
    collected = max(len(_META), len(_REPORTS))
    try:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"tests": tests, "collected": collected, "nodeids": list(_META)}, handle)
    except OSError as exc:
        # Loud, never silent: the step must not read a missing results file as "nothing ran".
        _LOG.warning("could not write the per-test results to %s: %s", path, exc)
        raise
