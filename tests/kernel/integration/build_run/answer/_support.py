"""A build run waiting at one of its three gates, as `leafcutter run` leaves it.

The record and request.json are written by the real start operation; the graph is then driven in
this process to the wanted gate with the stand-ins of the build-run tests. Answers go through the
real command surface; the continuation runs in its own process (``_worker.py``).

After the gate is reached, this process's stand-ins are replaced by healthy ones (red tests, right
code, caught wrong versions), so an in-process continuation behaves as the worker process does,
and ``project.calls`` holds only the calls made after the gate.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, cast

import pytest

from kernel.persistence.fsutil import file_lock
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.test_dk_900b_1_review import (
    _surviving_versions,
    _wrong_coder,
)
from tests.kernel.integration.planning_run.answer import _support as planning
from tests.kernel.integration.planning_run.answer._worker import scripted_only

ROOT = Path(__file__).resolve().parents[5]
WORKER = Path(__file__).resolve().parent / "_worker.py"
DEAD_WORKER = planning.DEAD_WORKER
RED, GREEN, WRONG = "red_gate", "green_gate", "wrong_version_check"
REASON = "all_new_tests_green_at_baseline"
#: The node whose record counts how often each gate's check ran.
CHECK_NODE = {RED: "red_gate", GREEN: "green_gate", WRONG: "wrong_version_check"}
_SPOIL = {GREEN: (_wrong_coder, 2), WRONG: (_surviving_versions, 99)}


class Waiting(planning.Waiting):
    """One project and the build run it holds at a gate."""

    record_before: bytes
    project: Any  # the build run's project, not the planning one the base class names

    def record(self) -> Any:
        return self.project.store().get_run(self.run_id)

    def steps(self) -> list[Any]:
        return self.project.store().read_step_runs(self.run_id)

    def node_ids(self) -> list[str]:
        return [step.node_id for step in self.steps()]

    def worker_command(self) -> list[str]:
        return [sys.executable, "-I", "-B", "-X", "utf8", str(WORKER), str(ROOT),
                str(self.project.install), str(self.calls_file)]

    def worker_roles(self) -> list[str]:
        return [call["assignment"]["role"] for call in self.worker_calls()]

    def settled(self) -> str:
        """Wait until the run stopped and its process let go of it."""
        super().settled()
        with file_lock(self.run_dir() / "drive.lock", timeout=240):
            pass
        return self.record().status.value

    def question(self) -> str:
        """The id of the one question the run waits at."""
        from kernel.graphs import run_facts
        from kernel.graphs.answering.waiting import open_questions

        (asked,) = open_questions(run_facts.load(self.project.store(), self.run_id))
        return asked.id

    def carry_on(self) -> Any:
        """Continue the run in this process, as after a process that died."""
        return sup.graph().continue_build_run(self.run_id, install_root=self.project.install)

    def commits(self) -> int:
        return int(sup.git(self.project.workspace, "rev-list", "--count", "HEAD"))

    def assert_nothing_delivered(self) -> None:
        assert self.project.step_calls() == [] and self.commits() == 1

    def assert_delivered_once(self) -> None:
        """One commit, catch-up, push and pull request; the run waits for the merge."""
        assert self.record().status.value == "waiting_host", self.record().failure
        assert [call["step"] for call in self.project.step_calls()] == [
            "commit_changes", "sync_with_main", "open_pr"]
        assert self.commits() == 2
        nodes = self.node_ids()
        for node in ("assemble_context", "changelog_entry", "stage_knowledge", "mark_done",
                     "commit", "catch_up_with_main", "push"):
            assert nodes.count(node) == 1, (node, nodes)
        assert len(list((self.project.workspace / "changelogs").glob("*.md"))) == 1
        assert self.project.requirement()["work_status"] == "done"

    def assert_cancelled_and_taken_back(self) -> None:
        workspace = self.project.workspace
        assert self.record().status.value == "cancelled", self.record().failure
        assert (workspace / _answers.RECORD_PATH).read_bytes() == self.record_before
        assert (workspace / _answers.SOURCE_PATH).read_text(encoding="utf-8") == _answers.BEFORE
        assert not (workspace / _answers.TEST_PATH).exists()
        assert list((workspace / "changelogs").glob("*.md")) == []
        self.assert_nothing_delivered()


def prepare_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """A plain terminal, the shared run location and the scripted provider only."""
    from kernel.graphs.workspace_steps import models

    planning.prepare_environment(monkeypatch)
    monkeypatch.setattr(models, "load_step_settings", scripted_only(models.load_step_settings))


def waiting_at(install: Path, base: Path, monkeypatch: pytest.MonkeyPatch,
               stage: str) -> Waiting:
    """Start a build run as the run command does and drive it to the gate of ``stage``."""
    from kernel.graphs import worker

    prepare_environment(monkeypatch)
    project = sup.make_project(install, base)
    record_before = (project.workspace / _answers.RECORD_PATH).read_bytes()
    started = worker.start_run(
        ["build-feature", _answers.AC_ID, "--workspace", str(project.workspace)],
        project.install, worker_command=DEAD_WORKER)
    with pytest.MonkeyPatch.context() as broken:
        sup.scenario(project, broken, tests="green" if stage == RED else "red")
        if stage in _SPOIL:
            spoil, drafts = _SPOIL[stage]
            spoil(broken, drafts)
        module = sup.graph()
        outcome = module.start_build_run(
            module.BuildRequest(_answers.AC_ID), install_root=project.install,
            workspace=project.workspace, run_id=started["run_id"],
            settings_file=project.settings)
    made = Waiting(cast(Any, project), base / "user config" / "leafcutter", monkeypatch, outcome)
    made.record_before = record_before
    assert outcome.status == "waiting_human", (outcome.status, made.record().failure)
    assert outcome.gate.stage == stage
    project.calls.clear()
    sup.scenario(project, monkeypatch)
    return made
