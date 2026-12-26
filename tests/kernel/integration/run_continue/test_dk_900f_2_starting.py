"""DK-900f-2 / -2-i: a command killed while its process starts, and what each command says
about a run that is being started or cannot be continued."""

from __future__ import annotations

import pytest

from kernel.contracts.enums import RunStatus
from kernel.persistence.base import NodeFailure
from kernel.persistence.fsutil import file_lock
from tests.kernel.integration.run_continue import _support as sup
from tests.kernel.integration.run_continue.test_dk_900f_2_window import (
    _DIES,
    _gated,
    _pending_run,
    _start_arguments,
    unstarted,  # noqa: F401 - a fixture
    waiting,  # noqa: F401 - a fixture
)
from tests.kernel.run_list_support import call, make_install, write_run

pytestmark = pytest.mark.shared_layout_reader

RUN = "gr-build-0001"
FAILURE = NodeFailure(
    node="green_gate", kind="crashed", code="step_crashed", attempt=1, handling="M3",
    restartable=True, remedy="fix it", input_fingerprint="sha256:00")


def _kill_the_caller_while_its_process_starts(run, tmp_path, monkeypatch, arguments):
    """Start a command whose process is held, kill the command, then look and resume again."""
    go, there = tmp_path / "go", tmp_path / "there"
    command = run.worker_command()
    gated = _gated(command, go)
    gate = gated.index("-c") + 1
    gated[gate] = f"open({str(there)!r}, 'w').close()\n" + gated[gate]
    monkeypatch.setattr(run, "worker_command", lambda: gated)
    caller = run.spawn(*arguments)
    run.run_id = sup.until(lambda: _pending_run(run.project.log_root),
                           "the new process to be started")
    sup.until(there.exists, "the new process to run")
    monkeypatch.setattr(run, "worker_command", lambda: command)
    try:
        caller.kill()
        caller.wait()
        status, entry = run.status(), run.listed()
        code, refused = run.command("resume", run.run_id)
    finally:
        go.touch()

    assert (status["process_alive"], status["can_continue"]) == (True, False), status
    assert status["resume_command"] is None and entry["process_alive"] is True, (status, entry)
    assert (code, refused["reason"]["code"]) == (2, "run_still_running"), refused
    assert run.settled() == "waiting_host", (run.record().failure, run.log())


def test_a_killed_resume_leaves_its_starting_process_alive_and_single(build_run, tmp_path,
                                                                     monkeypatch):
    # covers: DK-900f-2-i
    # angle: failure
    run = build_run(sup.GREEN_GATE)
    run.kill()
    run.hold_at(None)

    _kill_the_caller_while_its_process_starts(
        run, tmp_path, monkeypatch, ["resume", run.run_id])

    assert len(run.starts()) == 2 and run.nodes().count("green_gate") == 1


def test_a_killed_run_command_leaves_its_starting_process_alive(unstarted,  # noqa: F811
                                                                tmp_path, monkeypatch):
    # covers: DK-900f-2
    # angle: failure
    _kill_the_caller_while_its_process_starts(
        unstarted, tmp_path, monkeypatch, ["run", *_start_arguments(unstarted)])

    assert len(unstarted.starts()) == 1, unstarted.starts()


def test_a_failed_run_stays_failed_when_its_continued_process_cannot_start(build_run,
                                                                          monkeypatch):
    # covers: DK-900f-2
    # angle: failure
    run = build_run(sup.GREEN_GATE)
    run.kill()
    run.project.store().update_run(run.record().model_copy(
        update={"status": RunStatus.FAILED, "failure": FAILURE}))
    monkeypatch.setattr(run, "worker_command", lambda: _DIES)

    code, refused = run.command("resume", run.run_id)

    assert (code, refused["reason"]["code"]) == (2, "worker_start_failed"), refused
    record = run.record()
    assert (record.status, record.failure) == (RunStatus.FAILED, FAILURE)
    assert run.status()["can_continue"] is True


@pytest.mark.parametrize("name", ["submit", "cancel"])
def test_a_command_on_a_run_that_is_being_answered_says_so(waiting, name):  # noqa: F811
    # covers: DK-900f-2-i
    # angle: failure
    from kernel.interaction import channel_proof

    with file_lock(waiting.run_dir() / "answer.lock"):
        if name == "submit":
            code, refused = waiting.submit({"choice_id": "approve"})
        else:
            key = channel_proof.load_or_create_key(waiting.config_dir)
            proof = channel_proof.compute_proof(key, waiting.run_id, "cancel", 0, "terminal", {})
            code, refused = waiting.command(
                "cancel", waiting.run_id, "--channel", "terminal", "--proof", proof)

    assert (code, refused["reason"]["code"]) == (2, "run_still_running"), refused
    assert waiting.record().status.value == "waiting_human"


@pytest.mark.parametrize("case", ["no_fingerprint", "only_start_lock"])
def test_status_offers_no_resume_that_resume_would_refuse(tmp_path, capsys, case):
    # covers: DK-900f-2
    # angle: discrimination
    install, log_root = make_install(tmp_path)
    if case == "no_fingerprint":
        write_run(log_root, RUN, RunStatus.FAILED, run_kind="build",
                  failure=FAILURE.model_dump(mode="json"))
        (log_root / "runs" / RUN / "checkpoints.sqlite").touch()
        refusal = "route_fingerprint_missing"
    else:
        write_run(log_root, RUN, RunStatus.RUNNING, run_kind="build")
        (log_root / "runs" / RUN / "start.lock").touch()
        refusal = "run_not_continuable"

    _, status, _ = call(["status", RUN], install, capsys)
    _, result, _ = call(["result", RUN], install, capsys)
    code, refused, _ = call(["resume", RUN], install, capsys)

    assert (status["can_continue"], status["resume_command"]) == (False, None), status
    assert (result["failure"] or {}).get("resume_command") is None, result
    assert (code, refused["reason"]["code"]) == (2, refusal), refused
