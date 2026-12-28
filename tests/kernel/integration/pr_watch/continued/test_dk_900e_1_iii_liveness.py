"""DK-900e-1-iii with DK-900f-2: a run woken by the watching has a process like any other."""

from __future__ import annotations

import io
import json
import os
import signal
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

import pytest

from kernel.graphs import cli, run_control
from kernel.graphs.build_run import api
from kernel.graphs.pr_watch import wake
from kernel.graphs.resuming import liveness
from kernel.persistence.fsutil import file_lock
from tests.kernel.integration.pr_watch import _support as sup

pytestmark = pytest.mark.shared_layout_reader

DRIVER = Path(__file__).resolve().parent / "_held_watcher.py"
HOLD_POINTS = ["before-the-graph", "before-waiting-again"]


def _resume(waiting: Any) -> tuple[int, dict[str, Any]]:
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(io.StringIO()):
        code = cli.main(["resume", sup.RUN_ID], install_root=waiting.install)
    return code, json.loads(out.getvalue().strip().splitlines()[-1])


def _status(waiting: Any) -> dict[str, Any]:
    return run_control.run_status(waiting.install, sup.RUN_ID)


@pytest.fixture
def held_watcher(waiting, tmp_path) -> Iterator[Callable[[str], int]]:
    """Start a real watcher that stops inside the woken run; return its process id."""
    started: list[subprocess.Popen] = []

    def at(hold_at: str) -> int:
        waiting.show(done=6)  # the woken run reads GitHub before it takes the news
        line = [sys.executable, "-I", "-B", "-X", "utf8", str(DRIVER), str(sup.ROOT),
                str(waiting.install), str(tmp_path), sup.RUN_ID, hold_at]
        with open(tmp_path / "watcher.log", "ab") as log:
            started.append(subprocess.Popen(line, cwd=tmp_path, stdin=subprocess.DEVNULL,
                                            stdout=log, stderr=log))
        held = tmp_path / "held"
        return int(sup.until(lambda: held.is_file() and held.read_text(encoding="utf-8"),
                             "the watcher to be inside the woken run"))

    yield at
    for process in started:
        process.kill()
        process.wait(30)


@pytest.mark.parametrize("hold_at", HOLD_POINTS)
def test_a_run_woken_in_the_watcher_counts_as_alive_and_is_not_driven_twice(
        waiting, held_watcher, hold_at):
    # covers: DK-900e-1-iii
    # angle: seam
    held_watcher(hold_at)
    before = waiting.run_bytes()

    shown = _status(waiting)
    listed = sup.entry(run_control.list_runs(waiting.install))
    code, answer = _resume(waiting)

    assert (shown["status"], shown["process_alive"], shown["can_continue"],
            shown["resume_command"]) == ("running", True, False, None), shown
    assert listed["process_alive"] is True, listed
    assert (code, answer["reason"]["code"]) == (2, "run_still_running"), answer
    assert waiting.run_bytes() == before


@pytest.mark.parametrize("hold_at", HOLD_POINTS)
def test_a_watcher_killed_inside_the_woken_run_leaves_it_to_resume(
        waiting, held_watcher, hold_at):
    # covers: DK-900e-1-iii
    # angle: failure
    pid = held_watcher(hold_at)
    os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
    sup.until(lambda: not waiting.held(), "the killed watcher to let go")

    dead = sup.until(lambda: _status(waiting)["process_alive"] is False and _status(waiting),
                     "the run to read as dead")
    assert (dead["status"], dead["can_continue"], dead["resume_command"]) == (
        "running", True, f"leafcutter resume {sup.RUN_ID}"), dead

    waiting.show(done=5)
    code, answer = _resume(waiting)
    assert code == 0, answer

    sup.until(lambda: waiting.record().status.value != "running", "the continued run")
    if hold_at == "before-the-graph":  # the graph never took the news
        assert waiting.record().status.value == "waiting_host", waiting.record().failure
        sup.until(waiting.held, "the continued process to start the watching again")
    else:  # it did: the run asks, and there is nothing left to watch
        waiting.assert_asks()
        sup.until(lambda: not sup.processes_of(waiting.project.log_root, waiting.install),
                  "the continued process to end")
        assert not waiting.held()


def test_a_run_waiting_for_its_pull_request_is_neither_dead_nor_continuable(waiting):
    # covers: DK-900e-1-iii
    # angle: boundary
    # Woken once, so the run has had a process, with news that leaves it waiting.
    event = {"event": "checks", "checks_done": 5, "checks_total": 6, "merged": False}
    assert wake.wake(waiting.project.store(), sup.RUN_ID, event, waiting.install) == (True, None)
    assert (waiting.run_dir / liveness.PROCESS_LOCK).is_file()
    assert len(waiting.steps()) == 1

    shown = waiting.status()
    with file_lock(waiting.lock):
        listed = sup.entry(run_control.list_runs(waiting.install))
        code, answer = _resume(waiting)

    assert (shown["status"], shown["process_alive"], shown["can_continue"],
            shown["resume_command"]) == ("waiting_host", None, False, None), shown
    assert listed["process_alive"] is None, listed
    assert (code, answer["reason"]["code"]) == (2, "run_waiting"), answer


def test_a_failure_of_the_woken_run_is_recorded_while_its_process_still_holds_it(
        waiting, monkeypatch):
    # covers: DK-900e-1-iii
    # angle: seam
    def broken(env: Any, value: Any) -> None:
        message = "the drive broke"
        raise RuntimeError(message)

    real = wake._record
    held_meanwhile: list[bool] = []

    def record(*args: Any, **kwargs: Any) -> None:
        held_meanwhile.append(liveness.held(waiting.run_dir / liveness.PROCESS_LOCK))
        real(*args, **kwargs)

    monkeypatch.setattr(api, "drive", broken)
    monkeypatch.setattr(wake, "_record", record)
    waiting.show(done=6)

    waiting.watch(sup.Looks())

    assert held_meanwhile == [True]
    assert waiting.record().status.value == "failed"


def test_a_run_that_another_process_has_is_woken_at_a_later_look(waiting):
    # covers: DK-900e-1-iii
    # angle: discrimination
    waiting.show(done=6)
    seen: list[int] = []
    with sup.lock_taken_for(waiting.run_dir / liveness.PROCESS_LOCK, 600, lambda: None):
        waiting.watch(sup.Looks())
        seen.append(len(waiting.steps()))

    waiting.watch(sup.Looks())

    assert (seen, len(waiting.steps())) == ([0], 1)
