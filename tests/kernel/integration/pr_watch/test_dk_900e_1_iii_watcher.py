"""DK-900e-1-iii: one watcher per run, every 60 seconds, without a model, beyond its terminal."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

import psutil
import pytest

from kernel.contracts.enums import RunStatus
from kernel.graphs import runtime, worker
from tests.kernel.integration.build_run import _support as build
from tests.kernel.integration.pr_watch import _support as sup

pytestmark = pytest.mark.shared_layout_reader


def test_one_run_gets_one_watcher_that_looks_every_60_seconds_and_calls_no_model(
        waiting, monkeypatch):
    # covers: DK-900e-1-iii
    # angle: criterion
    project = waiting.project
    build.scenario(project, monkeypatch)
    waiting.show()
    project.calls.clear()
    usage = sum(len(step.usage) for step in project.steps())

    def second_watcher() -> None:
        assert waiting.held(), "the first watcher does not hold watch-2.lock"
        before = len(waiting.github.calls())
        assert waiting.watch(sup.Looks()), "a second watcher began to watch"
        assert len(waiting.github.calls()) == before, "a second watcher looked at GitHub"

    looks = sup.Looks(second_watcher, None)
    gone = project.workspace.with_name("cleared workspace")
    os.replace(project.workspace, gone)
    try:
        assert not waiting.watch(looks), "the watcher ended although checks are still running"
    finally:
        os.replace(gone, project.workspace)

    assert looks.seconds == [60, 60, 60]
    assert waiting.reads() == 3, "one read of the pull request per look"
    assert any(call[-1] == "repos/shop/plants/pulls/301" for call in waiting.github.calls())
    assert waiting.watch_json()["last_look_at"]
    assert not waiting.held(), "the lock outlives the watcher"
    assert project.calls == [] and waiting.steps() == []
    assert sum(len(step.usage) for step in project.steps()) == usage


@pytest.mark.skipif(sys.platform == "win32", reason="SIGHUP and a shebang gh: POSIX only")
def test_the_watcher_outlives_the_terminal_that_started_the_run(waiting):
    # covers: DK-900e-1-iii
    # angle: failure
    code = ("import sys; sys.path.insert(0, sys.argv[1]); "
            "from kernel.graphs.pr_watch.watcher import start_watching; "
            "start_watching(sys.argv[2], install_root=__import__('pathlib').Path(sys.argv[3]), "
            "interval_seconds=0.2); print('started', flush=True); sys.stdin.read()")
    caller = subprocess.Popen(
        [sys.executable, "-I", "-B", "-c", code, str(sup.ROOT), sup.RUN_ID, str(waiting.install)],
        cwd=waiting.project.workspace, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, encoding="utf-8", start_new_session=True)
    try:
        said = caller.stdout.readline().strip()
        assert said == "started", caller.communicate(timeout=60)
        os.killpg(caller.pid, signal.SIGHUP)
        caller.wait(60)
    finally:
        caller.kill()
        caller.communicate()

    first = sup.until(lambda: waiting.watch_json().get("last_look_at"), "a first look")
    sup.until(lambda: waiting.watch_json().get("last_look_at") not in (None, first),
              "a later look after the terminal is gone")
    assert waiting.held()
    workspace = waiting.project.workspace.resolve()
    watchers = sup.processes_of(waiting.project.log_root, waiting.install)
    assert len(watchers) == 1, watchers
    assert not Path(watchers[0].cwd()).resolve().is_relative_to(workspace)
    waiting.show(done=6)
    sup.until(waiting.steps, "the run to be woken")
    assert psutil.pid_exists(watchers[0].pid)


def test_a_watcher_that_starts_while_the_lock_is_looked_at_still_watches(waiting):
    # covers: DK-900e-1-iii
    # angle: discrimination
    waiting.run_dir.mkdir(exist_ok=True)
    at_release: list[int] = []
    looks = sup.Looks()
    with sup.lock_taken_for(waiting.lock, 0.5,
                            lambda: at_release.append(len(waiting.github.calls()))):
        assert not waiting.watch(looks), "the watcher gave up instead of waiting for the lock"
    assert at_release == [0], "it looked at GitHub while the lock was held"
    assert waiting.reads() == 1 and looks.seconds == [60]

    before = len(waiting.github.calls())
    looks = sup.Looks()
    with sup.lock_taken_for(waiting.lock, 60, lambda: None):
        assert waiting.watch(looks), "it did not end while another one holds the lock"
    assert len(waiting.github.calls()) == before and looks.seconds == []


@pytest.mark.parametrize("left", ["waiting_host", "completed"])
def test_a_continued_run_process_starts_the_watching_of_a_run_left_waiting(
        waiting, monkeypatch, left):
    # covers: DK-900e-1-iii
    # angle: boundary
    started: list[str] = []
    monkeypatch.setattr(sup.watcher(), "start_watching",
                        lambda run_id, **_: started.append(run_id))

    def continued(registry: Any, store: Any, run_id: str, interaction_id: str,
                  install_root: Any) -> None:
        if left != "waiting_host":
            runtime.set_run_status(store, run_id, RunStatus(left), "test")

    monkeypatch.setattr(worker, "resume_run", continued)

    code = worker.main([sup.RUN_ID, "--resume", "interaction-1"], install_root=waiting.install)

    assert code == 0
    assert started == ([sup.RUN_ID] if left == "waiting_host" else [])
