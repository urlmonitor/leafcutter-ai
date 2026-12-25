"""DK-900e-1: the run lives in its own process; the caller takes no part and gets no result."""

from __future__ import annotations

import os
import signal

from tests.kernel.integration.run_start import _driver
from tests.kernel.integration.run_start import _support as sup
from tests.kernel.run_list_support import ok


def test_start_result_passes_no_step_result_back_and_the_session_takes_no_part(project):
    # covers: DK-900e-1
    # angle: reachability
    """The gate stays shut until the caller is gone, so no step can have passed through it."""
    answered = project.command("run", "build-feature", sup.SUBJECT, caller="session",
                               new_session=os.name != "nt")
    answer = answered.ok()
    assert set(answer) == sup.ANSWER_KEYS
    assert (answer["status"], answer["route"]) == ("running", "build-feature")
    report = project.report(answer["run_id"])
    assert report["pid"] != answered.pid and sup.alive(report["pid"])
    assert project.step_records(answer["run_id"]) == []
    if os.name != "nt":
        try:
            os.killpg(answered.pid, signal.SIGHUP)  # the caller's terminal goes away
        except ProcessLookupError:
            pass  # nothing is left in the caller's group
    project.release()
    project.wait_status(answer["run_id"], "completed")
    assert len(project.step_records(answer["run_id"])) == 1


def test_worker_has_its_own_session_and_opens_no_console_window(project):
    # covers: DK-900e-1
    # angle: boundary
    answer = project.command("run", "build-feature", sup.SUBJECT).ok()
    report = project.report(answer["run_id"])
    if os.name != "nt":
        assert report["sid"] != os.getsid(0), "a hang-up of the caller would reach the worker"
        return
    assert report["window_visible"] is False
    assert report["console_cp"] != 0, "without a console every child of the run opens a window"
    assert os.getpid() not in report["attached"], "the worker shares the caller's console"


def test_started_run_is_listed_as_running_while_its_step_is_held(project, capsys):
    # covers: DK-900e-1
    # angle: seam
    answer = project.command("run", "build-feature", sup.SUBJECT).ok()
    project.report(answer["run_id"])
    listed = ok(["list"], project.install, capsys)["runs"]
    assert [(e["run_id"], e["status"]) for e in listed] == [(answer["run_id"], "running")]
    project.release()
    project.wait_status(answer["run_id"], "completed")


def test_route_that_raises_leaves_the_run_failed_with_the_workers_output(project, capsys):
    # covers: DK-900e-1
    # angle: failure
    answer = project.command("run", "raising-route", sup.SUBJECT).ok()
    project.wait_status(answer["run_id"], "failed")
    status = ok(["status", answer["run_id"]], project.install, capsys)
    assert status["reason"]["code"] == "worker_failed", status["reason"]
    log = project.log_root / "runs" / answer["run_id"] / "worker.log"
    sup.wait_for(lambda: _driver.EXPLOSION in log.read_text(encoding="utf-8"), "the worker log")


def test_worker_that_dies_right_after_the_start_leaves_its_output_in_the_run(project):
    # covers: DK-900e-1
    # angle: failure
    """A killed process writes no status; telling that it is gone is DK-900f-2's (run lock).
    What this record owes is that the record and the process's last output stay."""
    answer = project.command("run", "dying-route", sup.SUBJECT).ok()
    log = project.log_root / "runs" / answer["run_id"] / "worker.log"
    sup.wait_for(lambda: log.is_file() and _driver.LAST_WORDS in log.read_text(encoding="utf-8"),
                 "the dead worker's last words")
    assert project.record(answer["run_id"]).route == "dying-route"


def test_worker_that_cannot_be_started_is_refused_and_leaves_no_running_record(project):
    # covers: DK-900e-1
    # angle: failure
    project.command("run", "held-route", sup.SUBJECT, mode="bad-worker").refused(
        "worker_start_failed")
    assert [project.record(run_id).status.value for run_id in project.run_ids()] in (
        [], ["failed"])
