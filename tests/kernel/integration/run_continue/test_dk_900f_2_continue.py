"""DK-900f-2: a build run killed in its fifth step goes on from there, under the same id."""

from __future__ import annotations

import json

import pytest

from tests.kernel.integration.run_continue import _support as sup

pytestmark = pytest.mark.shared_layout_reader

_LATER = ["pr-reviewer", "test-breaker"]


def _killed_in_the_fifth_step(build_run) -> sup.Run:
    run = build_run(sup.GREEN_GATE)
    run.kill()
    assert run.nodes() == sup.FIRST_FOUR and run.roles() == ["test-writer", "python-coder"]
    run.hold_at(None)
    return run


def test_continue_resumes_same_run_id_and_thread_from_the_fifth_step(build_run):
    # covers: DK-900f-2
    # angle: criterion
    run = _killed_in_the_fifth_step(build_run)

    run.resume()

    assert run.settled() == "waiting_host", (run.record().failure, run.log())
    assert run.nodes()[len(sup.FIRST_FOUR)] == "green_gate", run.nodes()
    assert run.threads() == [run.run_id]
    assert len(run.starts()) == 2 and run.run_id in run.starts()[1]["args"]


def test_saved_steps_and_their_model_calls_are_not_run_again(build_run):
    # covers: DK-900f-2
    # angle: criterion
    run = _killed_in_the_fifth_step(build_run)

    run.resume()

    assert run.settled() == "waiting_host", (run.record().failure, run.log())
    assert run.roles() == ["test-writer", "python-coder", *_LATER]
    for node in (*sup.FIRST_FOUR, "green_gate"):
        assert run.nodes().count(node) == 1, run.nodes()
    run.assert_usage_counted_once()


def test_continue_creates_no_new_run(build_run):
    # covers: DK-900f-2
    # angle: criterion
    run = _killed_in_the_fifth_step(build_run)
    before = run.project.store().list_run_dirs()

    run.resume()
    run.settled()

    assert run.project.store().list_run_dirs() == before == [run.run_id]


def test_continue_through_run_command_subprocess(build_run):
    # covers: DK-900f-2
    # angle: reachability
    run = _killed_in_the_fifth_step(build_run)
    before = run.files()

    code, chosen = sup.answer_of(
        run.spawn("resume", run.run_id, "--from", "green_gate", production=True), "resume --from")
    assert (code, chosen["reason"]["code"]) == (2, "usage"), chosen
    assert run.files() == before, "the restart point cannot be chosen"
    events = len(run.project.store().read_events(run.run_id))

    code, answer = sup.answer_of(
        run.spawn("resume", run.run_id, production=True, CLAUDECODE="1"), "resume")

    assert (code, answer.get("run_id")) == (0, run.run_id), answer
    # the production worker has no stand-in reviewer, so it stops after the fifth step
    run.settled()
    assert run.nodes().count("green_gate") == 1, (run.nodes(), run.log())
    assert run.nodes()[:5] == [*sup.FIRST_FOUR, "green_gate"]
    added = [json.dumps(event.model_dump(mode="json")).lower()
             for event in run.project.store().read_events(run.run_id)[events:]]
    assert any("session" in event and ("resume" in event or "continu" in event)
               for event in added), added
