"""DK-900f-2-iii: a late report from a process of the run leaves a recorded cancel alone."""

from __future__ import annotations

import logging
from contextlib import suppress

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.answer import _race
from tests.kernel.integration.planning_run.answer.test_dk_900f_2_iii_race import (
    recorded_unapplied,
)
from tests.kernel.integration.planning_run.answer.test_dk_900f_2_iii_refused import (
    cancel_command,
)

pytestmark = pytest.mark.shared_layout_reader

BOOM = "the step broke for a reason of its own"


def test_late_reports_and_a_second_continue_leave_the_cancel_as_recorded(waiting):
    # covers: DK-900f-2-iii
    # angle: criterion
    from kernel.contracts.enums import RunStatus
    from kernel.graphs import runtime
    from kernel.persistence.base import NodeFailure

    run = waiting("ba")
    recorded_unapplied(run)
    store, graph = run.project.store(), sup.graph()
    runtime.set_run_status(store, run.run_id, RunStatus.WAITING_HUMAN, "control: taken")
    assert run.record().last_status_change.why == "control: taken", "a report changes nothing"
    cancel_command(run)
    saved = _race.kept(run.run_dir())

    for _ in range(2):
        with pytest.raises(graph.PlanningRefused):
            graph.continue_planning_run(run.run_id, install_root=run.project.install)
        assert _race.kept(run.run_dir()) == saved

    failure = NodeFailure(
        node="author_itpo", kind="crashed", code="step_crashed", attempt=1, handling="M3",
        restartable=True, remedy="late", input_fingerprint="sha256:" + "0" * 64)
    late = [(RunStatus.RUNNING, None), (RunStatus.WAITING_HUMAN, None),
            (RunStatus.COMPLETED, None), (RunStatus.FAILED, failure)]
    for status, failed in late:
        with suppress(Exception):  # the store may refuse aloud; only the record counts
            runtime.set_run_status(store, run.run_id, status, "a late report", failure=failed)

        assert _race.kept(run.run_dir()) == saved, status
        assert run.record().failure is None, status
        code, listed = run.command("list")
        rows = [row for row in listed["runs"] if row["run_id"] == run.run_id]
        assert code == 0 and [row["status"] for row in rows] == ["cancelled"], listed


@pytest.mark.parametrize("report", ["settles-at-a-gate", "step-stops", "step-raises"])
def test_a_planning_drive_that_reports_after_the_cancel_ends_as_cancelled(
        waiting, caplog, report):
    # covers: DK-900f-2-iii
    # angle: failure
    from kernel.graphs import runtime
    from kernel.graphs.planning.request import StageStop

    run = waiting("po")
    store, real = run.project.store(), runtime.record_step
    saved: list = []

    def inside_the_step(*args, **kwargs):
        if args[2] != "open_gate_ba" or saved:
            return real(*args, **kwargs)
        _race.write_cancel(store, run.run_id)
        saved.append(_race.kept(run.run_dir()))
        if report == "step-stops":
            raise StageStop("open_gate_ba", kind="check_failed", code="recorded_stop",
                            remedy="a recorded stop")
        if report == "step-raises":
            raise RuntimeError(BOOM)
        return real(*args, **kwargs)

    run.monkeypatch.setattr(runtime, "record_step", inside_the_step)
    caplog.set_level(logging.INFO)

    outcome = sup.answer(run.project, run.outcome)

    assert saved, "the drive never reached the gate of the business-analyst"
    assert outcome.status == "cancelled", (outcome.status, run.record().failure)
    assert _race.kept(run.run_dir()) == saved[0]
    assert run.record().failure is None
    errors = [logging.Formatter().format(r) for r in caplog.records if r.levelno >= logging.ERROR]
    if report == "step-raises":
        assert any("Traceback" in e and f"RuntimeError: {BOOM}" in e for e in errors), errors
    else:
        assert errors == [], "the refused report was logged as a crash"
