"""
MODULE: tests.kernel.integration.run_feedback._no_watchers
GOAL: No test reaches the real `gh`, and no test leaves a watching process behind.
BUSINESS CONTEXT: DK-900e-1-iii. A test that drives a build run until it waits, or lists such a
    run, starts a real detached watcher. It runs with -I, so the Python redirect of the GitHub
    stand-in does not reach it, and on Windows it would find gh.exe; it holds the run folder.
ARCHITECTURE: One module-scoped autouse fixture, imported by tests/conftest.py and
    unit_tests/standalone_agent/conftest.py; it acts on the test folders that start runs.
    There is no switch in product code. The real `gh` is hidden through PATH (on Windows its
    folder is left out, elsewhere a failing `gh` is put first); the stand-in of a test is still
    put in front. After the module, run and watching processes below its temporary folder are
    ended. Not a test module.
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

_MARKS = ("kernel.graphs.pr_watch.watcher", "kernel.graphs.worker", "_driver.py")
#: The test folders whose tests start runs.
_RUN_TESTS = ("kernel", "standalone_agent")


def _without_real_gh(base: Path) -> str:
    """Return a PATH on which no real `gh` is found."""
    parts = [part for part in os.environ.get("PATH", "").split(os.pathsep) if part]
    if os.name == "nt":
        names = ("gh.exe", "gh.cmd", "gh.bat")
        return os.pathsep.join(
            part for part in parts if not any((Path(part) / name).is_file() for name in names))
    blocked = base / "no-real-gh"
    blocked.mkdir(exist_ok=True)
    script = blocked / "gh"
    script.write_text("#!/bin/sh\necho 'no test reaches GitHub' >&2\nexit 1\n",
                      encoding="utf-8", newline="\n")
    script.chmod(0o755)
    return os.pathsep.join([str(blocked), *parts])


def _below(process: Any, folder: Path) -> bool:
    """Say whether this is a run or watching process of a folder below `folder`."""
    words = process.cmdline()
    if not any(mark in word for mark in _MARKS for word in words):
        return False
    return any(Path(word).is_relative_to(folder) for word in (*words, process.cwd()))


def end_processes(folder: Path) -> None:
    """End the run and watching processes of the folder, until none is left or three rounds."""
    import psutil  # noqa: PLC0415 - a developer requirement; only run tests get this far

    for _ in range(3):  # a run process that was just ending may have started its watcher
        found = []
        for process in psutil.process_iter(["name"]):
            if "python" not in (process.info["name"] or "").lower() or process.pid == os.getpid():
                continue
            with contextlib.suppress(psutil.Error, OSError):
                if _below(process, folder):
                    process.kill()
                    found.append(process)
        if not found:
            return
        psutil.wait_procs(found, timeout=30)


@pytest.fixture(scope="module", autouse=True)
def no_real_gh_and_no_watchers(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[None]:
    """Hide the real `gh` while a module of run tests runs, then end what it left running."""
    if not set(_RUN_TESTS) & set(request.path.parts[-6:]):
        yield
        return
    base = tmp_path_factory.getbasetemp()
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PATH", _without_real_gh(base))
        try:
            yield
        finally:
            end_processes(base)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: Older tests left watchers behind that asked the real gh.
#   (#DK-900e-1-iii)
# ====================================================================
