"""DK-900f-2 / -2-i: between a process's start and its taking the run lock the run is neither
dead nor started twice, and a process that dies there leaves the run to be continued."""

from __future__ import annotations

import os
import sys
import threading

import pytest

from tests.kernel.integration.build_run import _answers as build_answers
from tests.kernel.integration.build_run import _support as build
from tests.kernel.integration.planning_run.answer import _support as planning_answer
from tests.kernel.integration.run_continue import _support as sup
from tests.kernel.integration.run_start._support import clean_env

pytestmark = pytest.mark.shared_layout_reader

#: Runs the worker named after the go file only once that file exists.
_GATE = ("import os, runpy, sys, time\n"
         "go = sys.argv[1]\n"
         "ends = time.monotonic() + 100\n"
         "while not os.path.exists(go) and time.monotonic() < ends:\n"
         "    time.sleep(0.05)\n"
         "sys.argv = sys.argv[2:]\n"
         "runpy.run_path(sys.argv[0], run_name='__main__')\n")
#: A process that ends without ever taking the run.
_DIES = [sys.executable, "-c", "pass"]


def _gated(command: list[str], go) -> list[str]:
    """The same worker command, held before the kernel's worker takes the run."""
    worker = command.index(next(word for word in command if word.endswith("_worker.py")))
    return [*command[:worker], "-c", _GATE, str(go), *command[worker:]]


def _pending_run(run_root):
    found = list(run_root.glob("runs/*/start.pending"))
    return found[0].parent.name if found else None


def test_a_run_being_started_is_alive_and_is_not_started_again(build_run, tmp_path,
                                                             monkeypatch):
    # covers: DK-900f-2-i
    # angle: boundary
    run = build_run(sup.GREEN_GATE)
    run.kill()
    run.hold_at(None)
    go = tmp_path / "go"
    command = run.worker_command()
    monkeypatch.setattr(run, "worker_command", lambda: _gated(command, go))
    caller = run.spawn("resume", run.run_id)
    sup.until(lambda: _pending_run(run.project.log_root), "the new process to be started")
    monkeypatch.setattr(run, "worker_command", lambda: command)

    status, entry = run.status(), run.listed()
    code, refused = run.command("resume", run.run_id)
    assert caller.poll() is None, "the command answers only once the process has the run"
    go.touch()

    assert (status["process_alive"], status["can_continue"]) == (True, False), status
    assert entry["process_alive"] is True, entry
    assert (code, refused["reason"]["code"]) == (2, "run_still_running"), refused
    assert sup.answer_of(caller, "resume")[0] == 0
    assert run.settled() == "waiting_host", (run.record().failure, run.log())
    assert len(run.starts()) == 2 and run.nodes().count("green_gate") == 1


@pytest.fixture
def unstarted(build_install, tmp_path, monkeypatch):
    """A build project for which no run was started yet; its processes are ended afterwards."""
    for name in set(os.environ) - set(clean_env()):
        monkeypatch.delenv(name)
    run = sup.Run(build.make_project(build_install, tmp_path), "build", tmp_path, monkeypatch)
    yield run
    run.close()


def _start_arguments(run) -> list[str]:
    return ["build-feature", build_answers.AC_ID, "--workspace", str(run.project.workspace)]


def test_a_run_whose_first_process_is_starting_is_alive(unstarted, tmp_path, monkeypatch):
    # covers: DK-900f-2
    # angle: boundary
    run = unstarted
    go = tmp_path / "go"
    command = run.worker_command()
    monkeypatch.setattr(run, "worker_command", lambda: _gated(command, go))
    caller = run.spawn("run", *_start_arguments(run))
    run.run_id = sup.until(lambda: _pending_run(run.project.log_root),
                           "the new process to be started")
    monkeypatch.setattr(run, "worker_command", lambda: command)

    status = run.status()
    code, refused = run.command("resume", run.run_id)
    go.touch()

    assert (status["process_alive"], status["can_continue"]) == (True, False), status
    assert (code, refused["reason"]["code"]) == (2, "run_still_running"), refused
    assert sup.answer_of(caller, "run")[0] == 0
    run.settled()


def test_a_first_process_that_dies_before_taking_the_run_leaves_it_continuable(unstarted):
    # covers: DK-900f-2
    # angle: failure
    from kernel.graphs import worker

    run = unstarted
    run.run_id = worker.start_run(
        _start_arguments(run), run.project.install, worker_command=_DIES)["run_id"]

    dead = run.status()
    assert (dead["status"], dead["process_alive"], dead["can_continue"]) == \
        ("running", False, True), dead
    run.resume()

    assert run.settled() == "waiting_host", (run.record().failure, run.log())
    assert run.nodes().count("assemble_context") == 1, run.nodes()


def test_a_continued_process_that_dies_at_once_is_reported_and_can_be_repeated(build_run,
                                                                             monkeypatch):
    # covers: DK-900f-2
    # angle: failure
    run = build_run(sup.GREEN_GATE)
    run.kill()
    run.hold_at(None)
    command = run.worker_command()
    monkeypatch.setattr(run, "worker_command", lambda: _DIES)

    code, refused = run.command("resume", run.run_id)

    assert (code, refused["reason"]["code"]) == (2, "worker_start_failed"), refused
    assert (run.status()["process_alive"], run.status()["can_continue"]) == (False, True)
    monkeypatch.setattr(run, "worker_command", lambda: command)
    run.resume()
    assert run.settled() == "waiting_host", (run.record().failure, run.log())


@pytest.fixture
def waiting(planning_install, tmp_path, monkeypatch):
    """A planning run waiting at its first gate."""
    return planning_answer.waiting_at(planning_install, tmp_path, monkeypatch, "mockdata")


def test_an_answered_run_is_alive_while_its_process_starts(waiting, tmp_path):
    # covers: DK-900f-2
    # angle: seam
    from kernel.graphs import run_control

    go = tmp_path / "go"
    command = waiting.worker_command()
    at = next(i for i, word in enumerate(command) if word.endswith("_worker.py"))
    gated = [*command[:at], "-c", _GATE, str(go), *command[at:]]
    answers: list = []
    caller = threading.Thread(target=lambda: answers.append(
        waiting.submit({"choice_id": "approve"}, worker=gated)))
    caller.start()
    sup.until(lambda: (waiting.run_dir() / "start.pending").exists(), "the continuation")

    status = run_control.run_status(waiting.project.install, waiting.run_id)
    go.touch()
    caller.join(timeout=120)

    assert (status["status"], status["process_alive"]) == ("running", True), status
    assert answers[0][0] == 0, answers
    assert waiting.settled() == "waiting_human", waiting.record().failure


def test_an_answered_run_whose_process_never_started_is_continued_with_the_answer(waiting):
    # covers: DK-900f-2
    # angle: failure
    waiting.accepted({"choice_id": "approve"}, worker=planning_answer.DEAD_WORKER)
    before = waiting.node_ids()
    code, status = waiting.command("status", waiting.run_id)
    assert (code, status["process_alive"], status["can_continue"]) == (0, False, True), status

    code, answer = waiting.command("resume", waiting.run_id)

    assert (code, answer.get("run_id")) == (0, waiting.run_id), answer
    assert waiting.settled() == "waiting_human", waiting.record().failure
    assert len(waiting.node_ids()) > len(before), "the recorded answer was taken"


def test_a_record_that_is_being_replaced_is_read_on_a_second_try(tmp_path, monkeypatch):
    # covers: DK-900f-2
    # angle: failure
    from pathlib import Path

    from kernel.persistence.fsutil import read_text_or_none

    path = tmp_path / "run.json"
    path.write_text("{}", encoding="utf-8")
    real, denied = Path.read_text, []

    def replaced_twice(self, *args, **kwargs):
        if self == path and len(denied) < 2:
            denied.append(self)
            raise PermissionError(13, "Permission denied")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", replaced_twice)

    assert read_text_or_none(path) == "{}" and len(denied) == 2
