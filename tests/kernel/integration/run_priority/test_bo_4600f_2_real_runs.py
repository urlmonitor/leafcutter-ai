"""BO-4600f-2: a real planning run and a real build run in a clone of the project carry their
branch, and the priority committed on that branch in their workspace."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import stat
from typing import Any

import pytest
import yaml

from tests.kernel import run_priority_support as ranks
from tests.kernel.integration.build_run import _support as build
from tests.kernel.integration.planning_run import _support as planning
from tests.kernel.run_list_support import ok

pytestmark = pytest.mark.shared_layout_reader


def _clear_read_only(function, path, _error):
    """Remove what git wrote read-only (Windows refuses to delete it otherwise)."""
    os.chmod(path, stat.S_IWRITE)
    function(path)


def _private_install(layout: Path, project: Path) -> Path:
    """A private install inside `project`, which becomes the main checkout."""
    return Path(shutil.copytree(Path(layout) / ".leafcutter", project / ".leafcutter"))


def _as_main_checkout(seed: Path, project: Path) -> None:
    """Make `project` the main checkout on main, holding what `seed` holds."""
    shutil.copytree(seed, project, dirs_exist_ok=True)
    ranks.git(project, "branch", "-M", "main")
    exclude = project / ".git" / "info" / "exclude"
    exclude.write_text(".leafcutter/\n", encoding="utf-8")


def _clone(project: Path, workspace: Path, branch: str) -> Path:
    """Clone the main checkout and start the run's branch there."""
    ranks.git(project, "clone", "-q", "-c", "core.autocrlf=false", str(project), str(workspace))
    for key, value in (("user.email", "run@example.invalid"), ("user.name", "Run"),
                       ("core.hooksPath", "no-hooks")):
        ranks.git(workspace, "config", key, value)
    ranks.git(workspace, "checkout", "-q", "-b", branch)
    return workspace


def _entry(install: Path, run_id: str, capsys: Any) -> dict:
    (entry,) = [e for e in ok(["list"], install, capsys)["runs"] if e["run_id"] == run_id]
    return entry


def test_real_build_run_reads_its_priority_from_the_branch_in_its_workspace(
    shared_reference_layout, tmp_path, monkeypatch, capsys,
):
    # covers: BO-4600f-2
    # angle: reachability
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    branch = build._answers.BRANCH
    record = build._answers.RECORD_PATH
    project = tmp_path / "project"
    install = _private_install(shared_reference_layout, project)
    for name in build.STAND_INS:
        shutil.copyfile(build.HERE / "_stand_ins.py", install / "scripts" / name)
    seed = build.make_workspace(tmp_path / "seed", branch="main",
                                changes={"priority": "critical"})
    _as_main_checkout(seed, project)
    runs = build.make_project(install, tmp_path / "runs")
    runs.workspace = _clone(project, tmp_path / "clone" / "build workspace", branch)
    # main moves on after the run's workspace was cloned
    stored = yaml.safe_load((project / record).read_text(encoding="utf-8"))
    (project / record).write_text(
        yaml.safe_dump({**stored, "priority": "low"}, sort_keys=False),
        encoding="utf-8", newline="\n")
    ranks.commit(project, "lower the priority on main")
    build.scenario(runs, monkeypatch)

    assert build.start(runs).status == "waiting_host", runs.record().failure

    entry = _entry(install, build.RUN_ID, capsys)
    assert entry["branch"] == branch
    assert (entry["priority"], entry["priority_status"]) == ("critical", "set"), entry
    assert entry["priority_basis"]["read_from"] == branch


def test_real_planning_run_reads_criteria_that_exist_only_on_its_branch(
    shared_reference_layout, tmp_path, monkeypatch, capsys,
):
    # covers: BO-4600f-2
    # angle: reachability
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    project = tmp_path / "project"
    install = _private_install(shared_reference_layout, project)
    shutil.copyfile(planning.HERE / "_commit_stand_in.py",
                    install / "scripts" / "commit_changes.py")
    _as_main_checkout(planning.make_workspace(tmp_path / "seed"), project)
    runs = planning.make_project(install, tmp_path / "runs")
    shutil.rmtree(runs.workspace, onexc=_clear_read_only)
    runs.workspace = _clone(project, runs.workspace, planning.BRANCH)
    planning.scenario(runs, monkeypatch)
    outcome = planning.start(runs)
    while outcome.status == "waiting_human":
        answer = planning.decision(outcome)
        if outcome.gate.stage == "test_design":
            answer["priority"] = "critical"
        outcome = planning.graph().resume_planning_run(
            outcome.run_id, answer, install_root=install)
    assert outcome.status == "completed", runs.record().failure
    assert not list((project / planning.AC_STORE).rglob("UXP-1000*.yaml")), "branch only"

    entry = _entry(install, planning.RUN_ID, capsys)

    assert entry["branch"] == planning.BRANCH
    assert (entry["priority"], entry["priority_status"]) == ("critical", "set"), entry
    assert entry["priority_basis"]["read_from"] == planning.BRANCH
