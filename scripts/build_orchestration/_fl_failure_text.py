"""
MODULE: scripts/build_orchestration/_fl_failure_text.py
GOAL: Let the red and the green check of the fast lane say what each failing
    Python test failed with (criterion BO-2400a-4-v).
BUSINESS CONTEXT: Both checks start pytest with --tb=no (done_proof.py,
    done_proof_kind_support.py), so a failing test is only a name. This module
    adds, from the SAME single pytest run, the error message, the test line at
    which the test failed, the line at which the error was raised and a
    signature that recognises the same failure in another scratch folder.
ARCHITECTURE: One file, two halves. (1) ``with_failure_text`` is a decorator
    for verify_red_baseline and verify_green_and_coverage: it copies this file
    under a unique name into an own temp folder and hands that copy to the
    pytest child through PYTEST_ADDOPTS (-p) and PYTHONPATH, so nothing else of
    this package becomes importable in the tests. A python_command the project
    configured is first asked to import the copy (no test runs); if it cannot
    (e.g. ``-E``), the check runs untouched and gives no texts. (2) The copy, when imported
    with the plugin name, puts PYTEST_ADDOPTS, PYTHONPATH and sys.path back at
    once, before any conftest is loaded, and only where they still hold what
    the decorator put there; pytest_exception_interact appends one JSON line
    per failure. A failure is matched by the nodeid exactly as pytest -v prints
    it. A run that a file cannot be imported in ends unfinished (done_proof)
    and names no failing test, so it gets no text. The child copy imports
    nothing of this package (stdlib only). Vitest results get no text.
"""

from __future__ import annotations

import functools
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

# BO-2400a-4-v
_PREFIX = "fl_ft_"  # module name of the plugin copy; only that copy activates
_FILE_ENV = "FL_FAILURE_TEXT_FILE"
_SAVED_ENV = "FL_FAILURE_TEXT_SAVED"
_MANAGED = ("PYTEST_ADDOPTS", "PYTHONPATH", _FILE_ENV, _SAVED_ENV)
_FAILURES = "failures.jsonl"
_MAX_ERROR = 600
_MIN_ERROR = 150
_ERRORS_BUDGET = 20_000  # characters of JSON for all of ``errors``: an agent copies the reply
_LOAD_TIMEOUT_SECONDS = 60
_ADDR = re.compile(r"0x[0-9a-fA-F]+")
_KNOWN = "<known>"  # stands for a folder that differs between runs or machines
_TAIL = r"""[^\s'\"<>()\[\],;]*"""
_START = r"(?:[A-Za-z]:[\\/]|\\\\[\w.$-]+\\|/)"
# A quoted path may hold spaces; the quotes say where it ends.
_QUOTED_PATH = re.compile(r"""(?<!\w)(['"])((?:<known>|""" + _START + r""")(?:(?!\1).)*)\1""")
_PATH = re.compile(r"(?<![\w.])" + _START + _TAIL)
_KNOWN_PATH = re.compile(_KNOWN + _TAIL)
_ENVIRON = re.compile(r"environ\(\{(?:.*\}\)|.*)")
_state: dict = {"file": None}


# ---------------------------------------------------------------------------
# Parent side: the decorator
# ---------------------------------------------------------------------------


def _put_env(name: str, value: str | None) -> None:
    """Set environment variable *name*, or remove it when *value* is None."""
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value


def _make_folder() -> str | None:
    """Create the temp folder for the plugin copy and its output; None when impossible."""
    try:
        return tempfile.mkdtemp(prefix="fl_failure_text_")
    except OSError as exc:
        print(f"[fl-failure-text] no scratch folder, no error texts: {exc}", file=sys.stderr)
        return None


def _install(folder: str, saved: dict) -> str:
    """Copy this file into *folder* and hand it to the pytest child; return its module name."""
    name = f"{_PREFIX}{uuid.uuid4().hex}"
    shutil.copyfile(__file__, os.path.join(folder, f"{name}.py"))
    addopts = " ".join(p for p in (f"-p {name}", saved["PYTEST_ADDOPTS"]) if p)
    pypath = os.pathsep.join(p for p in (folder, saved["PYTHONPATH"]) if p)
    os.environ[_FILE_ENV] = os.path.join(folder, _FAILURES)
    os.environ[_SAVED_ENV] = json.dumps(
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
        _put_env(name, value)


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


def _same_file(path: str) -> str:
    """*path* in the one spelling two processes agree on."""
    return os.path.normcase(os.path.abspath(path))


def _names_of(answer: dict) -> list[str]:
    """Names of the failing tests of a green answer or the red tests of a red answer."""
    if "failing_tests" in answer:
        return list(answer["failing_tests"] or [])
    return [e["nodeid"] for e in answer.get("red") or []]


def _within_budget(errors: list[dict]) -> list[dict]:
    """Shorten the error texts evenly until all of *errors* fits; nothing else is touched."""
    cut = errors
    for limit in range(_MAX_ERROR, _MIN_ERROR - 1, -10):
        cut = [{**e, "error": e["error"][:limit]} for e in errors]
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


# ---------------------------------------------------------------------------
# Child side: the pytest hooks (stdlib only, nothing of this package)
# ---------------------------------------------------------------------------


def _restore_addopts(token: str, set_value: str, before: str | None) -> None:
    """Take the plugin out of PYTEST_ADDOPTS; keep what someone else wrote meanwhile."""
    current = os.environ.get("PYTEST_ADDOPTS")
    if current == set_value:
        _put_env("PYTEST_ADDOPTS", before)
    elif current and token in current:
        os.environ["PYTEST_ADDOPTS"] = current.replace(token, "").strip()


def _remove_search_path(own: str, before: str | None) -> None:
    """Take the plugin folder out of PYTHONPATH and sys.path; keep everything else."""
    sys.path[:] = [p for p in sys.path if _same_file(p or ".") != own]
    parts = os.environ.get("PYTHONPATH", "").split(os.pathsep)
    kept = [p for p in parts if not p or _same_file(p) != own]
    if len(kept) == len(parts):
        return
    joined = os.pathsep.join(kept)
    _put_env("PYTHONPATH", joined if joined or before is not None else None)


def _activate() -> None:
    """In the pytest child: remember the failure file, take the plugin out of the environment."""
    target = os.environ.pop(_FILE_ENV, None)
    if target is None:
        return
    _state["file"] = target
    saved = json.loads(os.environ.pop(_SAVED_ENV))
    _restore_addopts(f"-p {__name__}", saved["set"], saved["addopts"])
    _remove_search_path(_same_file(os.path.dirname(__file__)), saved["path"])


def _known_folders(rootdir: Path) -> list[str]:
    """Scratch, home and project folders, longest first: their names are not the failure."""
    scratch = tempfile.gettempdir()
    found = [scratch, os.path.expanduser("~"), str(rootdir)]
    found += [str(p) for p in (rootdir, *rootdir.parents) if (p / ".git").exists()][:1]
    try:
        found.append(os.path.join(scratch, f"pytest-of-{getpass.getuser()}"))
    except (OSError, KeyError, ImportError) as exc:
        print(f"[fl-failure-text] no user name to mask: {exc}", file=sys.stderr)
    found += [os.path.realpath(f) for f in found]
    return sorted({f for f in found if len(f) > 3}, key=len, reverse=True)


def _is_file_path(text: str) -> bool:
    """A known folder, a drive or share, or under an existing top folder (not a URL route)."""
    if text.startswith((_KNOWN, "\\\\")) or text[1:2] == ":":
        return True
    top = re.split(r"[\\/]", text[1:])[0]
    return bool(top) and os.path.isdir("/" + top)


def _mask(line: str, folders: list[str]) -> str:
    """Mask object addresses and file paths; numbers and the words after a path stay."""
    line = _ADDR.sub("0xADDR", line)
    flags = re.IGNORECASE if os.name == "nt" else 0
    for folder in folders:  # literally: these may hold spaces
        for form in (folder.replace("\\", "\\\\"), folder, folder.replace("\\", "/")):
            pattern = r"(?<![\w.-])" + re.escape(form) + r"(?![\w.-])"  # only where a path starts
            line = re.sub(pattern, _KNOWN, line, flags=flags)
    line = _QUOTED_PATH.sub(lambda m: "<path>" if _is_file_path(m[2]) else m[0], line)
    line = _KNOWN_PATH.sub("<path>", line)
    return _PATH.sub(lambda m: "<path>" if _is_file_path(m[0]) else m[0], line)


def _hide_environ(text: str) -> str:
    """Cut the braces of ``environ({...})`` reprs; drop only diff lines repeating an entry."""
    if "environ({" not in text:
        return text
    entries = [f"{key!r}: " for key in os.environ]
    lines = [_ENVIRON.sub("environ({<cut>})", line) for line in text.splitlines()]
    return "\n".join(line for i, line in enumerate(lines)
                     if i == 0 or not any(entry in line for entry in entries))


def _where(frame: tuple | None, root: Path) -> str:
    """``file:line`` of a frame, relative to the rootdir when inside it."""
    if frame is None:
        return ""
    path = Path(frame[0])
    try:
        shown = path.relative_to(root).as_posix()
    except ValueError:
        shown = path.name
    return f"{shown}:{frame[1]}"


def _shown(config, nodeid: str) -> str:
    """*nodeid* as pytest -v prints it: its file relative to the folder pytest started in."""
    file_part, sep, rest = nodeid.partition("::")
    started = str(config.invocation_params.dir)
    if _same_file(started) == _same_file(str(config.rootpath)):
        return nodeid
    path = os.path.join(str(config.rootpath), file_part)
    try:
        shown = os.path.relpath(path, started)
    except ValueError:  # another drive: pytest prints the full path
        shown = os.path.normpath(path)
    return shown + sep + rest


def _build_record(node, excinfo, nodeid: str) -> dict:
    """One failure record: how pytest shows the test and the answer's texts."""
    error = excinfo.value
    frames = [(str(e.path), e.lineno + 1) for e in excinfo.traceback]  # outermost first
    root = Path(str(node.config.rootpath))
    test_file = _same_file(str(node.path))
    own = [f for f in frames if _same_file(f[0]) == test_file]
    raised_at = _where(frames[-1] if frames else None, root)
    test_line = _where(own[-1], root) if own else raised_at
    message = str(error)
    name = type(error).__name__
    text = _hide_environ(f"{name}: {message}" if message else name)
    folders = _known_folders(root)
    return {
        "shown": _shown(node.config, nodeid),
        "text": {
            "error": text[:_MAX_ERROR],
            "test_line": test_line,
            "raised_at": raised_at,
            "signature": f"{test_line} {_mask(text.splitlines()[0], folders)}",
        },
    }


def pytest_exception_interact(node, call, report) -> None:
    """Append one JSON line for each failure (setup, call or teardown)."""
    target = _state["file"]
    if target is None or call.excinfo is None:
        return
    try:
        record = _build_record(node, call.excinfo, report.nodeid)
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
    # A hook that raises turns the run into an internal error and changes the verdict;
    # reading a foreign exception can raise anything.
    except Exception as exc:  # noqa: BLE001
        print(f"[fl-failure-text] no text for {report.nodeid}: {exc!r}", file=sys.stderr)


if __name__.startswith(_PREFIX):
    _activate()


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 10:00 [python-coder]: New. Error texts for failing Python tests come from the one pytest run via a plugin file handed over by environment; done_proof is untouched. (#fast-lane/BO-2400a-4-v)
# - 2026-12-29 12:00 [python-coder]: Review fixes: unique plugin copy in an own folder, load check before use, environment restored at import and only where unchanged, known folders masked literally, environ reprs cut. (#fast-lane/BO-2400a-4-v)
# - 2026-12-29 14:00 [python-coder]: Size budget for all of errors; only the braces of environ cut; folders masked where a path starts; load check without pipes. (#fast-lane/BO-2400a-4-v)
# ====================================================================
