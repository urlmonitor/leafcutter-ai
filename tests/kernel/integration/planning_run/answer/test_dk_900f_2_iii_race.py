"""DK-900f-2-iii: a cancel and a continue of one run at one moment, from two processes."""

from __future__ import annotations

from typing import Any

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.answer import _race
from tests.kernel.integration.planning_run.answer import _support as ans

pytestmark = pytest.mark.shared_layout_reader


class Killed(BaseException):
    """The process that recorded the answer dies here, before the run says running."""


def recorded_unapplied(run: ans.Waiting, action: str = "approve") -> bytes:
    """The Given state: the answer is in the ledger and the run still says waiting_human."""
    from kernel.graphs.answering import operations

    def die(*args: object) -> None:
        raise Killed

    with run.monkeypatch.context() as patch:
        patch.setattr(operations, "_change", die)
        with pytest.raises(Killed):
            run.submit({"choice_id": action})
    assert run.record().status.value == "waiting_human" and run.record().cancel is None
    return run.ledger().read_bytes()


def _cancel_child(run: ans.Waiting, label: str = "cancel") -> _race.Child:
    return _race.Child(
        run.project.install, run.calls_file.parent / "race", label, "cancel", run.run_id,
        _race.cancel_proof(run.config_dir, run.run_id), str(run.config_dir))


def _continue_child(run: ans.Waiting) -> _race.Child:
    return _race.Child(
        run.project.install, run.calls_file.parent / "race", "continue", "continue",
        run.run_id, str(run.calls_file))


def _raced(run: ans.Waiting, order: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Race the two; return (cancel's answer, continue's answer)."""
    cancel, going = _cancel_child(run), _continue_child(run)
    if order == "cancel-first":
        return _race.race(cancel, going)
    continued, cancelled = _race.race(going, cancel)
    return cancelled, continued


@pytest.mark.parametrize("order", ["cancel-first", "continue-first"])
def test_cancel_and_continue_from_two_processes_accept_exactly_one(waiting, order):
    # covers: DK-900f-2-iii
    # angle: discrimination
    run = waiting("ba")
    recorded_unapplied(run)

    cancelled, continued = _raced(run, order)

    accepted = [cancelled["exit"] == 0, continued["ok"]]
    assert accepted == ([True, False] if order == "cancel-first" else [False, True]), (
        cancelled, continued)
    assert (run.record().cancel is not None) == (order == "cancel-first"), run.record()


def test_the_cancel_command_as_its_own_process_stops_a_continue_already_under_way(waiting):
    # covers: DK-900f-2-iii
    # angle: reachability
    run = waiting("ba")
    recorded_unapplied(run)
    steps, commits = run.node_ids(), run.project.commits()
    going = _continue_child(run)
    try:
        going.reached("read")
        cancel = _cancel_child(run, label="-").answer()
        going.release("write")
        going.release("go")
        continued = going.answer()
    finally:
        going.stop()

    assert (cancel["exit"], cancel.get("status")) == (0, "cancelled"), cancel
    assert (continued["ok"], continued.get("type")) == (False, "PlanningRefused"), continued
    assert "cancel" in continued["text"], continued
    assert run.worker_calls() == [], "a model was called after the cancel"
    assert run.node_ids() == steps and run.project.commits() == commits
    code, status = run.command("status", run.run_id)
    assert (code, status["status"]) == (0, "cancelled"), status


def test_continue_recorded_first_goes_on_once_with_approve(waiting):
    # covers: DK-900f-2-iii
    # angle: criterion
    run = waiting("ba")
    recorded = recorded_unapplied(run)
    steps = run.node_ids()

    cancelled, continued = _raced(run, "continue-first")

    assert cancelled["exit"] == 2, cancelled
    assert cancelled["reason"]["code"] == "run_not_cancellable", cancelled
    assert "running" in cancelled["reason"]["text"], cancelled
    assert continued == {"exit": 0, "ok": True, "status": "waiting_human"}, continued
    assert len(run.worker_calls()) == 1, run.worker_calls()
    added = run.node_ids()[len(steps):]
    assert added.count("gate_ba") == 1 and added.count("open_gate_itpo") == 1, added
    assert run.ledger().read_bytes() == recorded and run.record().cancel is None
    with pytest.raises(sup.graph().PlanningRefused):
        sup.graph().continue_planning_run(run.run_id, install_root=run.project.install)
