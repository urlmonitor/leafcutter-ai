"""DK-900f-2-i: a run that is still running is not continued, so it never has two processes."""

from __future__ import annotations

import pytest

from tests.kernel.integration.run_continue import _support as sup

pytestmark = pytest.mark.shared_layout_reader


def _assert_refused_as_running(code: int, answer: dict) -> None:
    assert code == 2, answer
    assert answer["reason"]["code"] == "run_still_running", answer
    assert "still running" in answer["reason"]["text"], answer


def test_continue_of_a_running_run_is_refused_with_stable_code(build_run):
    # covers: DK-900f-2-i
    # angle: discrimination
    run = build_run(sup.GREEN_GATE)
    before = run.files()

    _assert_refused_as_running(*run.command("resume", run.run_id))

    assert run.files() == before
    run.kill()  # the control: the same record, now without a process, is continued
    run.hold_at(None)
    run.resume()
    assert run.settled() == "waiting_host", (run.record().failure, run.log())


def test_refused_continue_starts_no_second_process_and_runs_no_step_twice(build_run):
    # covers: DK-900f-2-i
    # angle: criterion
    run = build_run(sup.GREEN_GATE)

    _assert_refused_as_running(*run.command("resume", run.run_id))
    run.release()

    assert run.settled() == "waiting_host", (run.record().failure, run.log())
    assert len(run.starts()) == 1, run.starts()
    for node in (*sup.FIRST_FOUR, "green_gate", "review"):
        assert run.nodes().count(node) == 1, run.nodes()


def test_continue_refusal_through_run_command_subprocess(build_run):
    # covers: DK-900f-2-i
    # angle: reachability
    run = build_run(sup.GREEN_GATE)

    _assert_refused_as_running(*sup.answer_of(
        run.spawn("resume", run.run_id, production=True, CLAUDECODE="1"), "resume"))

    assert len(run.starts()) == 1 and run.nodes() == sup.FIRST_FOUR


def test_two_continue_commands_at_the_same_moment_start_one_process(build_run, tmp_path):
    # covers: DK-900f-2-i
    # angle: boundary
    run = build_run(sup.GREEN_GATE)
    run.kill()
    run.hold_at(sup.GREEN_GATE)  # the one new process stays alive while both commands answer
    go = tmp_path / "go"
    callers = [run.spawn("resume", run.run_id, go=go) for _ in range(2)]
    sup.until(lambda: len(list(tmp_path.glob("go.caller-*"))) == 2, "both commands to load")
    go.touch()

    answers = [sup.answer_of(caller, "resume") for caller in callers]

    assert sorted(code for code, _ in answers) == [0, 2], answers
    _assert_refused_as_running(*next(found for found in answers if found[0] == 2))
    run.held_pid()
    run.release()
    assert run.settled() == "waiting_host", (run.record().failure, run.log())
    assert len(run.starts()) == 2, run.starts()
    assert run.nodes().count("green_gate") == 1, run.nodes()
