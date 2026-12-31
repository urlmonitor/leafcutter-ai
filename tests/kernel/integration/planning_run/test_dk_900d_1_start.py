"""DK-900d-1: the start entry as the `run` command's worker calls it (DK-900e-1).

The command writes the run record itself and its worker then calls
``start_planning_run(request, install_root=..., workspace=..., run_id=...)``.
"""

from __future__ import annotations

import json

import pytest

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader


def test_a_run_record_that_already_exists_is_adopted_not_created_again(project, monkeypatch):
    # covers: DK-900d-1
    # angle: seam
    from kernel.persistence.base import RunRecord

    sup.scenario(project, monkeypatch)
    project.store().create_run(RunRecord(run_id=sup.RUN_ID, root_task_id="task-from-command"))
    before = project.record()

    outcome = sup.start(project)

    assert (outcome.run_id, outcome.status) == (sup.RUN_ID, "waiting_human")
    record = project.record()
    assert (record.root_task_id, record.created_at) == (before.root_task_id, before.created_at)
    assert (record.run_kind, record.name) == ("planning", _answers.REQUEST)
    assert record.status.value == "waiting_human"
    assert [path.name for path in (project.log_root / "runs").iterdir()] == [sup.RUN_ID]


def test_a_start_without_a_run_id_creates_the_record(project, monkeypatch):
    # covers: DK-900d-1
    # angle: boundary
    sup.scenario(project, monkeypatch)

    outcome = sup.start(project, run_id=None)

    assert outcome.run_id and outcome.status == "waiting_human"
    assert [path.name for path in (project.log_root / "runs").iterdir()] == [outcome.run_id]
    assert project.record(outcome.run_id).run_kind == "planning"


def test_a_request_read_from_a_json_file_may_carry_lists(project, monkeypatch, tmp_path):
    # covers: DK-900d-1
    # angle: real_artifact
    """JSON has no tuples: ``nodes`` arrives as a list and must reach the analyst unchanged."""
    sup.scenario(project, monkeypatch)
    module = sup.graph()
    source = tmp_path / "request.json"
    source.write_text(json.dumps({
        "text": _answers.REQUEST, "component": _answers.COMPONENT, "flow": sup.FLOW,
        "nodes": list(sup.NODES)}), encoding="utf-8")
    request = module.PlanningRequest(**json.loads(source.read_text(encoding="utf-8")))

    outcome = module.start_planning_run(
        request, install_root=project.install, workspace=project.workspace, run_id=sup.RUN_ID,
        settings_file=project.settings)
    sup.advance_to(project, outcome, "ba")

    (analyst,) = [call for call in project.calls if call["role"] == "business-analyst"]
    assert (analyst["flow"], analyst["nodes"]) == (sup.FLOW, list(sup.NODES))
