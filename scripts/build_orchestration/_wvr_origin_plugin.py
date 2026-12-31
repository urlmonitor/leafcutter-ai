"""
MODULE: scripts/build_orchestration/_wvr_origin_plugin.py
GOAL: The in-suite half of the which-code-did-the-test-read check: record every open of an altered
    file at its WORKSPACE path, and every test that starts a process.
BUSINESS CONTEXT: TQ-500g-1-xxvii. A run counts only for the altered copy. A test that imports or
    opens the workspace's own file sees correct code and would read as a false survivor.
ARCHITECTURE: Standard library only and no pytest import, because it also loads in the Python
    processes a test starts (through the ``sitecustomize.py`` ``_wvr_origin`` writes beside a copy
    of this file). ``sys.addaudithook``; config from env ``LEAFCUTTER_WVR_ORIGIN``
    (``{"files": [...], "out": path}``); the current test is passed on in env so children name it.
"""

from __future__ import annotations

import json
import os
import sys

CONFIG_ENV = "LEAFCUTTER_WVR_ORIGIN"
TEST_ENV = "LEAFCUTTER_WVR_ORIGIN_TEST"
_SPAWNS = frozenset({"subprocess.Popen", "os.system", "os.posix_spawn", "os.spawn", "os.startfile",
                     "_winapi.CreateProcess"})
_STATE: dict = {}


def _note(kind: str, path: str = "") -> None:
    """Append one event of the current test to the output file."""
    line = json.dumps({"test": os.environ.get(TEST_ENV, ""), "kind": kind, "path": path}) + "\n"
    try:
        fd = os.open(_STATE["out"], os.O_WRONLY | os.O_APPEND | os.O_CREAT)
        try:
            os.write(fd, line.encode("utf-8"))
        finally:
            os.close(fd)
    except OSError as exc:
        print(f"[wvr-origin] could not record: {exc}", file=sys.stderr)


def _source_name(path: str) -> str:
    """The source file a ``__pycache__`` file stands for, else *path* itself."""
    folder, name = os.path.split(path)
    if name.endswith(".pyc") and os.path.basename(folder) == "__pycache__":
        return os.path.join(os.path.dirname(folder), name.split(".", 1)[0] + ".py")
    return path


def _watched(path: object) -> str | None:
    """The watched file *path* names, or ``None``."""
    if not isinstance(path, (str, bytes, os.PathLike)):
        return None
    named = _source_name(os.fsdecode(path))
    if os.path.normcase(os.path.basename(named)) not in _STATE["names"]:
        return None
    real = os.path.normcase(os.path.realpath(named))
    return real if real in _STATE["files"] else None


def _hook(event: str, args: tuple) -> None:
    """The audit hook: opens of watched files and process starts."""
    if event == "open" and args:
        found = _watched(args[0])
        if found:
            _note("read", found)
    elif event in _SPAWNS:
        _note("spawn")


def install() -> None:
    """Install the hook once, when the config is present."""
    if _STATE or not os.environ.get(CONFIG_ENV):
        return
    try:
        config = json.loads(os.environ[CONFIG_ENV])
        files = {os.path.normcase(os.path.realpath(p)) for p in config["files"]}
        _STATE.update(files=files, names={os.path.basename(p) for p in files}, out=config["out"])
    except (ValueError, KeyError, TypeError) as exc:
        print(f"[wvr-origin] unreadable {CONFIG_ENV}: {exc}", file=sys.stderr)
        return
    sys.addaudithook(_hook)


def pytest_configure(config: object) -> None:
    """Install before collection imports anything."""
    install()


def pytest_collectstart(collector: object) -> None:
    """Name the module being collected: what it reads counts for every test in it."""
    path = getattr(collector, "path", None)
    os.environ[TEST_ENV] = path.resolve().as_posix() if path is not None and path.is_file() else ""


def pytest_collectreport(report: object) -> None:
    """Collection of one node ended."""
    os.environ[TEST_ENV] = ""


def pytest_runtest_logstart(nodeid: str, location: tuple) -> None:
    """A test starts: forget the collector."""
    os.environ[TEST_ENV] = ""


def pytest_runtest_setup(item) -> None:  # noqa: ANN001 -- pytest.Item, not imported here
    """Name the running test, and note a watched module its module already holds (imported earlier)."""
    os.environ[TEST_ENV] = item.path.resolve().as_posix() + "::" + item.nodeid.partition("::")[2]
    module = getattr(item, "module", None)
    for value in list(vars(module).values()) if module is not None else []:
        owner = sys.modules.get(getattr(value, "__module__", None) or "") if callable(value) else value
        found = _watched(getattr(owner, "__file__", None)) if _STATE and isinstance(owner, type(sys)) else None
        if found:
            _note("read", found)


def pytest_runtest_logfinish(nodeid: str, location: tuple) -> None:
    """A test ended."""
    os.environ[TEST_ENV] = ""


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder/TQ-500g-1-xxvii]: Created: audit hook for workspace reads and process starts.
# ====================================================================
