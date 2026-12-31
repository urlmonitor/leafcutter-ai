"""DK-900f-2: status, the run list and `wait` know that a killed run's process is gone."""

from __future__ import annotations

import pytest

from tests.kernel.integration.run_continue import _support as sup

pytestmark = pytest.mark.shared_layout_reader


def test_status_of_killed_worker_reports_process_not_alive_and_can_continue(build_run):
    # covers: DK-900f-2
    # angle: criterion
    run = build_run(sup.GREEN_GATE)
    living = run.status()
    assert (living.get("process_alive"), living.get("can_continue")) == (True, False), living
    assert living["resume_command"] is None

    run.kill()
    before = run.files()
    dead = run.status()

    assert (dead.get("process_alive"), dead.get("can_continue")) == (False, True), dead
    assert dead["resume_command"] == f"leafcutter resume {run.run_id}"
    assert dead["current_step_id"] == "green_gate"
    assert run.files() == before, "reading a status writes nothing"


def test_list_status_and_wait_agree_about_the_dead_process_and_wait_ends(build_run):
    # covers: DK-900f-2
    # angle: seam
    run = build_run(sup.GREEN_GATE)
    waiting, reads = run.spawn_wait()

    def looked_twice() -> bool:
        assert waiting.poll() is None, "the wait ended although the run's process lives"
        return reads.is_file() and len(reads.read_text(encoding="utf-8").splitlines()) >= 2

    sup.until(looked_twice, "the wait to look at the living run")
    run.kill()

    code, woken = sup.answer_of(waiting, "the wait that saw the process die")
    late, _ = run.spawn_wait()
    late_code, at_once = sup.answer_of(late, "a wait started after the death")
    status, entry = run.status(), run.listed()

    assert (code, late_code) == (0, 0), (woken, at_once)
    for answer in (woken, at_once, status, entry):
        assert answer["run_id"] == run.run_id
        assert answer.get("process_alive") is False, answer
    assert len({a["status"] for a in (woken, at_once, status, entry)}) == 1, (
        woken, at_once, status, entry)
