"""Red-first test of BO-4600f-2: a route run records the ids of its criteria while it runs."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
from typing import Any

import pytest

from tests.kernel.integration.build_run import _support as build
from tests.kernel.integration.planning_run import _support as planning

pytestmark = pytest.mark.shared_layout_reader


def _watch(monkeypatch, record_file) -> list[tuple[str, Any]]:
    """Note run.json's ac_ids at the start of every specialist step."""
    from kernel.standalone_agent import graph_node

    seen: list[tuple[str, Any]] = []
    inner = graph_node.run_assignment

    def reading(assignment, **parameters):
        data = json.loads(record_file.read_text(encoding="utf-8"))
        seen.append((assignment["role"], data.get("ac_ids")))
        return inner(assignment, **parameters)

    monkeypatch.setattr(graph_node, "run_assignment", reading)
    return seen


def _planning_case(base, layout, monkeypatch) -> None:
    install = base.mktemp("planning-install") / "consumer" / ".leafcutter"
    shutil.copytree(layout / ".leafcutter", install)
    shutil.copyfile(planning.HERE / "_commit_stand_in.py",
                    install / "scripts" / "commit_changes.py")
    project = planning.make_project(install, base.mktemp("planning"))
    planning.scenario(project, monkeypatch)
    seen = _watch(monkeypatch, project.log_root / "runs" / planning.RUN_ID / "run.json")

    planning.run_to_end(project)

    by_role = dict(seen)
    assert seen[0][1] == [], f"an empty list from the start on, got {seen[0]}"
    drafted = by_role["business-analyst"]
    assert drafted, "the product owner's ids are on disk before the analyst starts"
    later = by_role["it-po"]
    assert set(drafted) < set(later), (drafted, later)
    final = json.loads((project.log_root / "runs" / planning.RUN_ID / "run.json").read_text(
        encoding="utf-8"))["ac_ids"]
    state = planning.graph().read_planning_state(planning.RUN_ID, install_root=project.install)
    assert sorted(final) == sorted(state["ac_ids"]) and len(final) == len(set(final))
    assert set(final) <= planning.NEW_IDS and final


def _build_case(base, layout, monkeypatch) -> None:
    from kernel.persistence.base import RunRecord

    project = build.make_project(
        build.install_copy(layout, base.mktemp("build-install")), base.mktemp("build"))
    build.scenario(project, monkeypatch)
    # the run was started for another label than the set it resolves
    project.store().create_run(RunRecord(
        run_id=build.RUN_ID, root_task_id="route:build-feature", route="build-feature",
        subject_ids=["UXP-920a"]))
    seen = _watch(monkeypatch, project.log_root / "runs" / build.RUN_ID / "run.json")

    build.start(project)

    assert seen, "no specialist step ran"
    assert seen[0][1] == [build._answers.AC_ID], seen


def test_run_records_its_criteria_ids_while_it_runs(
    shared_reference_layout, tmp_path_factory, monkeypatch,
):
    # covers: BO-4600f-2
    # angle: real_artifact
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    with monkeypatch.context() as patch:
        _planning_case(tmp_path_factory, Path(shared_reference_layout), patch)
    with monkeypatch.context() as patch:
        _build_case(tmp_path_factory, Path(shared_reference_layout), patch)
