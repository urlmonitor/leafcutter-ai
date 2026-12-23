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

import ast
import inspect
import json
import logging
import os
import re
import sys
from pathlib import Path

import pytest
from _rt_outcomes import build_results

_LOG = logging.getLogger("run_tests.plugin")
_STREAM = None
_COVERS_RE = re.compile(r"(?:#|//)\s*covers:\s*([^\n]+)")
_ADDRESS_RE = re.compile(r"(\bat )0x[0-9a-fA-F]+")
_REPORTS: dict[str, list[tuple[str, str, str | None]]] = {}
_META: dict[str, dict] = {}
_MESSAGES: dict[str, str] = {}
_KNOWN: dict[str, dict] = {}
_EXC_TYPES: dict[str, str] = {}
_TAILS: dict[str, str] = {}
TAIL_LINES = 15
_EXC_PROPERTY = "rt_exc_type"
_STRICT_SEEN: list[str | None] = []


def pytest_configure(config):
    """Open the event stream next to the results file (never on an xdist worker).

    Every event is flushed as it happens, so a run cut short by a timeout or a kill still leaves
    the results reached so far (TQ-700e-2).
    """
    global _STREAM
    altered = os.environ.get("RT_CODE_ROOT")
    if altered:  # TQ-700d-4: after pytest's own pythonpath ini entries, so the named copy wins
        sys.path.insert(0, os.path.join(altered, "scripts"))
    path = os.environ.get("RT_RESULTS_FILE")
    if not path or hasattr(config, "workerinput"):
        return
    try:
        _STREAM = open(path + ".stream", "w", encoding="utf-8")  # noqa: SIM115 - closed at unconfigure
    except OSError as exc:
        _LOG.warning("could not open the result stream %s.stream: %s", path, exc)


def _note_strict() -> None:
    """Remember the AC_ENFORCE_STRICT value present in this process right now (TQ-700c-1-i).

    Adds no test and no report, so no reported count changes; the value is what the session's
    own code sees, never the step's setting.
    """
    value = os.environ.get("AC_ENFORCE_STRICT")
    if value not in _STRICT_SEEN:
        _STRICT_SEEN.append(value)
        _emit({"k": "strict", "value": value})


def pytest_collection_finish(session):  # noqa: ARG001 - pytest hook signature
    """Observe the strict value after the project's own configuration has been imported."""
    _note_strict()


def pytest_runtest_logstart(nodeid, location):  # noqa: ARG001 - pytest hook signature
    """Observe the strict value again before each test, so a mid-session reset is seen."""
    _note_strict()


def pytest_unconfigure(config):
    """Close the event stream."""
    global _STREAM
    if _STREAM is not None:
        _STREAM.close()
        _STREAM = None


def _emit(event: dict) -> None:
    """Append one event line to the stream and flush it (no-op when no stream is open)."""
    if _STREAM is None:
        return
    try:
        _STREAM.write(json.dumps(event) + "\n")
        _STREAM.flush()
    except (OSError, ValueError) as exc:
        _LOG.warning("could not stream a result event: %s", exc)


def _find_def(body: list, name: str):
    """The function definition called *name* directly inside *body*, or None."""
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    return None


def _ast_source(item) -> str | None:
    """Source text of the test as DEFINED in its file, resolved from the syntax tree (TQ-700g-2-ii).

    A decorator that renames or hides the function cannot change this: the node is found by the
    collected name, inside its class when it has one. None when the file or node cannot be read.
    """
    name = getattr(item, "originalname", None) or item.name
    try:
        text = Path(str(item.path)).read_text(encoding="utf-8")
        tree = ast.parse(text)
    except (OSError, ValueError, SyntaxError, AttributeError) as exc:
        _LOG.warning("cannot resolve %s from its source file: %s", item.nodeid, exc)
        return None
    scope = tree.body
    owner = getattr(item, "cls", None)
    if owner is not None:
        holder = next((n for n in scope if isinstance(n, ast.ClassDef) and n.name == owner.__name__), None)
        if holder is None:
            return None
        scope = holder.body
    node = _find_def(scope, name)
    return None if node is None else ast.get_source_segment(text, node)


def _covers_of(item) -> list[str]:
    """Every AC id on the covers tag of the test's source (empty when unreadable)."""
    source = _ast_source(item)
    if source is None:
        try:
            source = inspect.getsource(item.function)
        except (OSError, TypeError, AttributeError):
            return []
    ids: list[str] = []
    for match in _COVERS_RE.finditer(source):
        ids.extend(t for t in re.split(r"[\s,]+", match.group(1).strip()) if t)
    return ids


def _narrow_to_requested(config, items) -> None:
    """Keep only the requested node ids of files named solely by node id (TQ-700a-3).

    pytest aborts the whole session on a node id it cannot find, so the step hands pytest the
    file and this narrows the collection; an id no file defines then reaches the step as not
    collected instead of cancelling every other requested test.
    """
    only = json.loads(os.environ.get("RT_ONLY_IDS") or "{}")
    keep, dropped = [], []
    for item in items:
        wanted = only.get(item.nodeid.split("::")[0])
        matches = wanted is None or any(
            item.nodeid == w or item.nodeid.startswith((w + "[", w + "::")) for w in wanted)
        (keep if matches else dropped).append(item)
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = keep


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    """Remember file, function, case id and covers for every collected test.

    Runs last so tests the suite's own selection deselected are not counted as collected.
    """
    _narrow_to_requested(config, items)
    for item in items:
        callspec = getattr(item, "callspec", None)
        _META[item.nodeid] = {
            "file": item.nodeid.split("::")[0],
            "function": getattr(item, "originalname", None) or item.name,
            "case_id": callspec.id if callspec is not None else None,
            "covers": _covers_of(item),
        }
        _emit({"k": "meta", "nodeid": item.nodeid, **_META[item.nodeid]})


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):  # noqa: ARG001 - pytest hook signature
    """Attach the exception class the run observed to the report (TQ-700e-4).

    A report property travels with the report across an xdist worker boundary, so the kind is
    read from what was raised, never from the test's name, docstring or message text.
    """
    outcome = yield
    report = outcome.get_result()
    if call.when == "call" and call.excinfo is not None:
        report.user_properties.append((_EXC_PROPERTY, call.excinfo.type.__name__))


def _note_properties(report) -> None:
    """Remember the exception class and the known-failing list facts a report carries."""
    props = dict(getattr(report, "user_properties", None) or [])
    exc_type = props.get(_EXC_PROPERTY)
    if exc_type is not None:
        _EXC_TYPES.setdefault(report.nodeid, exc_type)
    if "known_failing_ticket_ref" in props:
        _KNOWN.setdefault(report.nodeid, {"ticket_ref": props["known_failing_ticket_ref"],
                                          "expiry": props.get("known_failing_expiry") or None})


def _record(report) -> None:
    """Store one report (test phase or collection) under its node id."""
    when = getattr(report, "when", None) or "collect"
    _note_properties(report)
    wasxfail = getattr(report, "wasxfail", None)
    _REPORTS.setdefault(report.nodeid, []).append(
        (when, report.outcome, None if wasxfail is None else str(wasxfail)))
    is_known = report.nodeid in _KNOWN and report.outcome == "skipped"
    if (report.outcome == "failed" or is_known) and report.nodeid not in _MESSAGES:
        crash = getattr(getattr(report, "longrepr", None), "reprcrash", None)
        text = getattr(crash, "message", None) or str(report.longrepr)
        # Object memory addresses differ run to run; fix them so one request repeats exactly (TQ-700d-4).
        _MESSAGES[report.nodeid] = _ADDRESS_RE.sub(r"\g<1>0x0", text)
        if report.nodeid not in _TAILS:
            full = _ADDRESS_RE.sub(r"\g<1>0x0", str(getattr(report, "longreprtext", "") or report.longrepr))
            _TAILS[report.nodeid] = "\n".join(full.splitlines()[-TAIL_LINES:])
    elif report.outcome == "skipped" and wasxfail is None and report.nodeid not in _MESSAGES:
        # A skip's longrepr is (file, line, "Skipped: <reason>"); keep the reason (TQ-700e-1-i).
        longrepr = report.longrepr
        text = longrepr[2] if isinstance(longrepr, tuple) and len(longrepr) == 3 else str(longrepr)
        _MESSAGES[report.nodeid] = text.removeprefix("Skipped: ")
    _emit({"k": "report", "nodeid": report.nodeid, "when": when, "outcome": report.outcome,
           "wasxfail": None if wasxfail is None else str(wasxfail),
           "message": _MESSAGES.get(report.nodeid), "exc_type": _EXC_TYPES.get(report.nodeid),
           "known": _KNOWN.get(report.nodeid), "traceback_tail": _TAILS.get(report.nodeid)})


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
    results = build_results(_META, _REPORTS, _MESSAGES, exc_types=_EXC_TYPES, known=_KNOWN,
                            tails=_TAILS)
    results["strict_values"] = list(_STRICT_SEEN)
    try:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(results, handle)
    except OSError as exc:
        # Loud, never silent: the step must not read a missing results file as "nothing ran".
        _LOG.warning("could not write the per-test results to %s: %s", path, exc)
        raise
