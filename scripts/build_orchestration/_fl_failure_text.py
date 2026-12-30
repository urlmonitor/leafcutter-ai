"""
MODULE: scripts/build_orchestration/_fl_failure_text.py
GOAL: Let the red and the green check of the fast lane say what each failing
    Python test failed with (criterion BO-2400a-4-v).
BUSINESS CONTEXT: Both checks start pytest with --tb=no (done_proof.py,
    done_proof_kind_support.py), so a failing test is only a name. This module
    adds, from the SAME single pytest run, the error message, the test line at
    which the test failed, the line at which the error was raised and a
    signature that recognises the same failure in another scratch folder.
ARCHITECTURE: ``with_failure_text`` is a decorator for verify_red_baseline and
    verify_green_and_coverage: it copies _fl_failure_plugin.py under a unique
    name into an own temp folder and hands that copy to the pytest child through
    PYTEST_ADDOPTS (-p) and PYTHONPATH, so nothing of this package becomes
    importable in the tests. A python_command the project configured is first
    asked to import the copy (no test runs); if it cannot (e.g. ``-E``), the
    check runs untouched and gives no texts. A failure is matched by the nodeid
    exactly as pytest -v prints it. A run that a file cannot be imported in ends
    unfinished (done_proof) and names no failing test, so it gets no text.
    Vitest results get no text.
"""

from __future__ import annotations

import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import _fl_failure_plugin
from _fl_failure_plugin import FILE_ENV, PREFIX, SAVED_ENV, put_env

# BO-2400a-4-v
_MANAGED = ("PYTEST_ADDOPTS", "PYTHONPATH", FILE_ENV, SAVED_ENV)
_FAILURES = "failures.jsonl"
MAX_ERROR = 600
_MIN_ERROR = 150
_ERRORS_BUDGET = 20_000  # characters of JSON for all of ``errors``: an agent copies the reply
_LOAD_TIMEOUT_SECONDS = 60


# ---------------------------------------------------------------------------
# Parent side: the decorator
# ---------------------------------------------------------------------------


def _make_folder() -> str | None:
    """Create the temp folder for the plugin copy and its output; None when impossible."""
    try:
        return tempfile.mkdtemp(prefix="fl_failure_text_")
    except OSError as exc:
        print(f"[fl-failure-text] no scratch folder, no error texts: {exc}", file=sys.stderr)
        return None


def _install(folder: str, saved: dict) -> str:
    """Copy the plugin into *folder* and hand it to the pytest child; return its module name."""
    name = f"{PREFIX}{uuid.uuid4().hex}"
    shutil.copyfile(_fl_failure_plugin.__file__, os.path.join(folder, f"{name}.py"))
    addopts = " ".join(p for p in (f"-p {name}", saved["PYTEST_ADDOPTS"]) if p)
    pypath = os.pathsep.join(p for p in (folder, saved["PYTHONPATH"]) if p)
    os.environ[FILE_ENV] = os.path.join(folder, _FAILURES)
    os.environ[SAVED_ENV] = json.dumps(
        {"set": addopts, "addopts": saved["PYTEST_ADDOPTS"], "path": saved["PYTHONPATH"]}
    )
    os.environ["PYTEST_ADDOPTS"] = addopts
    os.environ["PYTHONPATH"] = pypath
    return name


def _can_load(name: str, test_root) -> bool:
    """True when the interpreter that will run the tests can import the plugin.

    A ``-p`` plugin that cannot be imported stops pytest before it collects, so
    a python_command that ignores PYTHONPATH would turn a failing test into a
    missing one. Only a command the project configured can do that (``-E``, a
    wrapper), so only that one is asked. No test runs here.
    """
    from project_python import resolve_project_python

    judge = resolve_project_python(test_root)
    if judge.source != "configured":
        return True
    command = [*judge.argv, "-c", f"import {name}"]
    try:
        # no pipes: a grandchild would hold them open and the limit would not hold on Windows
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=_LOAD_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"[fl-failure-text] cannot ask the interpreter, no error texts: {exc}", file=sys.stderr)
        return False
    return done.returncode == 0


def _prepare(folder: str, saved: dict, test_root) -> bool:
    """Set the environment up for the texts; False (environment as before) when not possible."""
    try:
        loads = _can_load(_install(folder, saved), test_root)
    except (OSError, ValueError, ImportError) as exc:
        print(f"[fl-failure-text] no error texts: {exc}", file=sys.stderr)
        loads = False
    if not loads:
        _restore(saved)
    return loads


def _restore(saved: dict) -> None:
    """Put the caller's environment variables back."""
    for name, value in saved.items():
        put_env(name, value)


def _read_failures(target: str) -> list[dict]:
    """The failure records the pytest child wrote, in the order it wrote them."""
    found: list[dict] = []
    try:
        lines = Path(target).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return found  # no file: nothing failed
    except OSError as exc:
        print(f"[fl-failure-text] cannot read failures: {exc}", file=sys.stderr)
        return found
    for line in lines:
        try:
            found.append(json.loads(line))
        except ValueError as exc:
            print(f"[fl-failure-text] bad failure line skipped: {exc}", file=sys.stderr)
    return found


def _remove_folder(folder: str) -> None:
    """Delete the temp folder."""
    try:
        shutil.rmtree(folder)
    except OSError as exc:
        print(f"[fl-failure-text] scratch folder not removed: {exc}", file=sys.stderr)


def _slashed(nodeid: str) -> str:
    """A nodeid with forward slashes, so both spellings of one path agree."""
    return nodeid.replace("\\", "/")


def _names_of(answer: dict) -> list[str]:
    """Names of the failing tests of a green answer or a red one, old tests among them."""
    if "failing_tests" in answer:
        return list(answer["failing_tests"] or [])
    others = [*(answer.get("preexisting") or []), *(answer.get("inconclusive") or [])]
    return [e["nodeid"] for e in answer.get("red") or []] + [
        e["nodeid"] for e in others if e.get("outcome") in ("FAILED", "ERROR")]


def _shorten(text: str, limit: int) -> str:
    """*text* in at most *limit* characters: its start and, twice as long, its end.

    The reason often stands at the end; a mark says how much was left out between.
    """
    if len(text) <= limit:
        return text
    mark = " [... {} characters left out ...] "
    head = limit // 3
    over = len(text) - limit
    tail = limit - head - len(mark.format(over + len(mark.format(over))))  # exactly *limit*
    return text[:head] + mark.format(len(text) - head - tail) + text[-tail:]


def _within_budget(errors: list[dict]) -> list[dict]:
    """Shorten the error texts evenly until all of *errors* fits; nothing else is touched."""
    cut = errors
    for limit in range(MAX_ERROR, _MIN_ERROR - 1, -10):
        cut = [{**e, "error": _shorten(e["error"], limit)} for e in errors]
        if len(json.dumps(cut)) < _ERRORS_BUDGET:
            break
    return cut


def _attach_errors(answer, failures: list[dict]):
    """Add ``errors`` to *answer* when a named failing test has a record."""
    if not isinstance(answer, dict) or not failures:
        return answer
    tests: dict = {}
    for record in failures:  # the first record of a test wins
        tests.setdefault(_slashed(record["shown"]), record["text"])
    errors = [{"nodeid": name, **tests[_slashed(name)]}
              for name in dict.fromkeys(_names_of(answer)) if _slashed(name) in tests]
    if errors:
        answer["errors"] = _within_budget(errors)
    return answer


def with_failure_text(check):
    """Decorate a fast-lane check so its answer gains ``errors`` (BO-2400a-4-v).

    The environment of the caller is put back when the check ends, also after
    an error.
    """

    @functools.wraps(check)
    def wrapper(*args, **kwargs):
        folder = _make_folder()
        if folder is None:
            return check(*args, **kwargs)
        saved = {name: os.environ.get(name) for name in _MANAGED}
        failures: list[dict] = []
        try:
            loads = _prepare(folder, saved, kwargs.get("test_root"))
            answer = check(*args, **kwargs)
            if loads:
                failures = _read_failures(os.path.join(folder, _FAILURES))
        finally:
            _restore(saved)
            _remove_folder(folder)
        return _attach_errors(answer, failures)

    return wrapper


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 10:00 [python-coder]: New. Error texts for failing Python tests come from the one pytest run via a plugin file handed over by environment; done_proof is untouched. (#fast-lane/BO-2400a-4-v)
# - 2026-12-29 12:00 [python-coder]: Review fixes: unique plugin copy in an own folder, load check before use, environment restored at import and only where unchanged, known folders masked literally, environ reprs cut. (#fast-lane/BO-2400a-4-v)
# - 2026-12-29 14:00 [python-coder]: Size budget for all of errors; only the braces of environ cut; folders masked where a path starts; load check without pipes. (#fast-lane/BO-2400a-4-v)
# - 2026-12-29 20:00 [python-coder]: The plugin half is a file of its own; failed old and inconclusive tests of the red check get their entry, too. (#fast-lane/BO-2400a-4-v)
# - 2026-12-30 [python-coder]: A long error keeps its start and its end; the reason often stands last. (#fast-lane/BO-2400a-4-vi)
# ====================================================================
