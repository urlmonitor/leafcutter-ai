"""BO-4600f-1: answering a gate with "cancel" reads like cancelling a waiting run: the gate
step was not done."""

from __future__ import annotations

from typing import Any

import pytest

from tests.kernel.integration.build_run import _support as build
from tests.kernel.integration.build_run import test_dk_900b_1_review as gates
from tests.kernel.integration.planning_run import _support as planning
from tests.kernel.integration.run_view import _support as sup

pytestmark = pytest.mark.shared_layout_reader


def _gate_step_is_pending(install: Any, run_id: str, step: str, capsys: Any) -> None:
    entry, status = sup.shown(install, run_id, capsys)
    assert entry["status"] == "cancelled"
    shown = sup.statuses(status)
    assert shown[step] == "pending", shown
    assert not [name for name, state in shown.items() if state in sup.ACTIVE], shown


def test_planning_gate_answered_with_cancel_is_not_done(
    shared_reference_layout, tmp_path_factory, monkeypatch, capsys,
):
    # covers: BO-4600f-1
    # angle: reachability
    project = sup.planning_project(shared_reference_layout, tmp_path_factory, monkeypatch)
    outcome = planning.start(project)

    assert planning.answer(project, outcome, "cancel").status == "cancelled"

    _gate_step_is_pending(project.install, planning.RUN_ID, "gate_mockdata", capsys)


def test_build_gate_answered_with_cancel_is_not_done(
    shared_reference_layout, tmp_path_factory, monkeypatch, capsys,
):
    # covers: BO-4600f-1
    # angle: reachability
    project = sup.build_project(shared_reference_layout, tmp_path_factory, monkeypatch)
    gates._wrong_coder(monkeypatch, 99)
    assert build.start(project).status == "waiting_human"

    assert gates._answer(project, gates.GREEN_GATE, "cancel").status == "cancelled"

    _gate_step_is_pending(project.install, build.RUN_ID, "code_decision", capsys)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: Red-first tests of the second review's gate finding; the
#   coordinator asked the coder to write them. (#BO-4600f-1)
# ====================================================================
