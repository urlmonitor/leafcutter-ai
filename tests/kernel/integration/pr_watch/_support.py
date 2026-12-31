"""
MODULE: tests.kernel.integration.pr_watch._support
GOAL: One real build run waiting for the checks of its pull request, and what drives and observes
    the watching of it: looks counted through the injected `sleep`, the stand-in for GitHub, the
    watcher's files, the project's settings and the processes a test leaves behind.
BUSINESS CONTEXT: DK-900e-1-iii and DK-900e-1-iv. No network, no credentials, no model.
ARCHITECTURE: Not a test module. The interface the coder must provide, as the test design fixes it:

kernel/graphs/pr_watch/watcher.py   (importable without LangGraph)
    watch(run_id, *, install_root, interval_seconds=None, call_timeout_seconds=None,
          sleep=time.sleep)          watches in this process until it ends; `sleep` is called once
                                     between two looks, with the interval, and for nothing else
    start_watching(run_id, *, install_root, interval_seconds=None, call_timeout_seconds=None)
                                     the one detached start
    <run>/watch-2.lock, <run>/watch.json (last_look_at, ...), <run>/watch.log
"""

from __future__ import annotations

import contextlib
import importlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast

import psutil

from kernel.persistence.fsutil import file_lock
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as build
from tests.kernel.integration.run_feedback import _gh_stand_in as gh

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RUN_ID = build.RUN_ID
SIX = build.REQUIRED
HEAD = "a" * 40
WAIT_SECONDS = 90


def watcher() -> Any:
    """The module this lane adds."""
    return importlib.import_module("kernel.graphs.pr_watch.watcher")


class StopWatching(BaseException):
    """Ends a watcher from inside its `sleep`; no `except Exception` can swallow it."""


class Looks:
    """The injected `sleep`: action i runs in the pause after look i+1; then one more look."""

    def __init__(self, *actions: Callable[[], None] | None, limit: int | None = None) -> None:
        self.actions = actions
        self.limit = limit or len(actions) + 1
        self.seconds: list[float] = []
        self.failed: BaseException | None = None

    def __call__(self, seconds: float) -> None:
        index = len(self.seconds)
        self.seconds.append(seconds)
        action = self.actions[index] if index < len(self.actions) else None
        if action:
            try:
                action()
            except BaseException as exc:
                self.failed = exc
                raise StopWatching from exc
        if len(self.seconds) >= self.limit:
            raise StopWatching


class Waiting:
    """The waiting build run of one test and its GitHub."""

    def __init__(self, project: build.Project, github: gh.GitHub, saved: Path) -> None:
        self.project, self.github, self._saved = project, github, saved
        self.install = project.install
        self.run_dir = project.log_root / "runs" / RUN_ID
        self.lock = self.run_dir / watcher().LOCK_FILE

    def restore(self) -> None:
        """Put the run back to the moment it began to wait."""
        kill_left(self)
        shutil.rmtree(self.project.log_root)
        shutil.copytree(self._saved, self.project.log_root)
        self.github.state.with_suffix(".calls").unlink(missing_ok=True)

    def show(self, *, done: int = 5, **shown: Any) -> None:
        """What GitHub shows: an open pull request, `done` of six required checks finished."""
        given = {"head": HEAD, "branch": _answers.BRANCH, "checks": results(done), **shown}
        if "rules" not in given and "protection" not in given:
            given["rules"] = SIX
        self.github.show(**given)

    def watch(self, looks: Looks, **arguments: Any) -> bool:
        """Watch in this process; True when the watcher ended by itself."""
        try:
            watcher().watch(RUN_ID, install_root=self.install, sleep=looks, **arguments)
        except StopWatching:
            if looks.failed is not None:
                raise looks.failed from None
            return False
        return True

    def start(self, interval_seconds: float = 0.2) -> None:
        watcher().start_watching(RUN_ID, install_root=self.install,
                                 interval_seconds=interval_seconds)

    def steps(self) -> list[Any]:
        """The notifications the run took: one completed merge-watch step per wake-up."""
        return [step for step in self.project.steps()
                if (step.node_id, step.outcome) == ("watch_merge", "completed")]

    def record(self) -> Any:
        return self.project.record()

    def assert_asks(self) -> None:
        """The checks finished on the open pull request: the run asks about the merge, once."""
        record = self.record()
        assert (record.status.value, record.failure) == ("waiting_human", None), \
            record.last_status_change
        asked = [packet.question for packet, answered in
                 self.project.store().list_interactions(RUN_ID) if not answered]
        assert [text.split("?")[0] for text in asked] == ["Merge pull request 301"], asked
        rounds = [step for step in self.project.steps() if step.node_id == "open_gate_merge"]
        assert len(rounds) == 1, "the question was opened more than once"

    def wait_again(self) -> None:
        """Put the run back to waiting for the checks, keeping what the watching noted."""
        noted = (self.run_dir / "watch.json").read_bytes()
        self.restore()
        (self.run_dir / "watch.json").write_bytes(noted)

    def run_bytes(self) -> bytes:
        return (self.run_dir / "run.json").read_bytes()

    def watch_json(self) -> dict[str, Any]:
        path = self.run_dir / "watch.json"
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def watch_log(self) -> str:
        path = self.run_dir / "watch.log"
        return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""

    def held(self) -> bool:
        return held(self.lock)

    def status(self) -> dict[str, Any]:
        """The status answer; the lock is held meanwhile, so the status starts no watcher."""
        from kernel.graphs import run_control

        guard = contextlib.nullcontext() if self.held() else file_lock(self.lock)
        with guard:
            return run_control.run_status(self.install, RUN_ID)

    def reads(self) -> int:
        """How often the pull request itself was read."""
        return sum(call[-1].endswith("pulls/301") for call in self.github.calls())


def results(done: int, last: str = "success") -> dict[str, str]:
    """Six checks, the first `done` finished (the sixth with `last`), the rest running."""
    return {name: "pending" if index >= done else last if index == 5 else "success"
            for index, name in enumerate(SIX)}


def held(lock: Path) -> bool:
    """Say whether somebody holds this lock, without waiting for it."""
    if not lock.is_file():
        return False
    try:
        with file_lock(lock, timeout=0):
            return False
    except TimeoutError:
        return True


@contextlib.contextmanager
def lock_taken_for(lock: Path, seconds: float, before_release: Callable[[], None]
                   ) -> Iterator[None]:
    """Hold the lock from another thread for `seconds`, or until the block ends if sooner."""
    taken, over = threading.Event(), threading.Event()

    def hold() -> None:
        with file_lock(lock):
            taken.set()
            over.wait(seconds)
            before_release()

    thread = threading.Thread(target=hold, daemon=True)
    thread.start()
    assert taken.wait(30), "the lock could not be taken"
    try:
        yield
    finally:
        over.set()
        thread.join(30)


def until(check: Callable[[], Any], what: str) -> Any:
    """Poll until check() returns something true."""
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        found = check()
        if found:
            return found
        assert time.monotonic() < deadline, f"gave up waiting for {what}"
        time.sleep(0.05)


def processes_of(*folders: Path) -> list[psutil.Process]:
    """The other Python processes that name one of these folders, or run in it."""
    marks = [str(folder) for folder in folders]
    found = []
    for process in psutil.process_iter(["name"]):
        if process.pid == os.getpid() or "python" not in (process.info["name"] or "").lower():
            continue
        with contextlib.suppress(psutil.Error, OSError):
            if process.status() == psutil.STATUS_ZOMBIE:
                continue
            words = [*process.cmdline(), process.cwd()]
            if any(mark in word for mark in marks for word in words):
                found.append(process)
    return found


def kill_folders(*folders: Path) -> None:
    """End every process of these folders."""
    found = processes_of(*folders)
    for process in found:
        with contextlib.suppress(psutil.Error):
            process.kill()
    psutil.wait_procs(found, timeout=30)


def kill_left(run: Waiting) -> None:
    kill_folders(run.project.log_root, run.install)


def command(run: Waiting, base: Path, *args: str, mode: str = "spy", barrier: str = "-",
            name: str = "report") -> subprocess.Popen[str]:
    """Start one command in a fresh process; finish it with `answer`."""
    line = [sys.executable, "-I", "-B", "-X", "utf8", str(HERE / "_command.py"), str(ROOT),
            str(run.install), str(base / f"{name}.json"), barrier, mode, *args]
    return subprocess.Popen(line, cwd=base, encoding="utf-8", errors="replace",
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)


def answer(process: subprocess.Popen[str]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (answer, report) of a started command, which must succeed."""
    try:
        out, err = process.communicate(timeout=WAIT_SECONDS)
    finally:
        process.kill()
    assert process.returncode == 0, out + err
    report = Path(cast(list[str], process.args)[8])
    return json.loads(out.strip().splitlines()[-1]), json.loads(report.read_text("utf-8"))


def entry(listing: dict[str, Any], run_id: str = RUN_ID) -> dict[str, Any]:
    return next(item for item in listing["runs"] if item["run_id"] == run_id)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [test-writer]: Red-first support for the watching of a pull request.
#   (#DK-900e-1-iii) (#DK-900e-1-iv)
# - 2026-12-28 [test-writer]: Finished checks on an open request now lead to the merge question.
#   (#BO-4600i-1-vii)
# ====================================================================
