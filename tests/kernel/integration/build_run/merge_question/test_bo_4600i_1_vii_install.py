"""BO-4600i-1-vii: the installed copy asks and merges on the person's answer."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.answer import _support as ans
from tests.kernel.integration.build_run.merge_question import _support as mq

pytestmark = [pytest.mark.shared_layout_reader, mq.LINUX_ONLY]


def _driver(project: sup.Project, *args: str) -> dict:
    """One command of the installed-copy driver in a fresh, isolated process."""
    command = [sys.executable, "-I", "-B", "-X", "utf8", str(sup.HERE / "_driver.py"),
               str(sup.HERE / "_answers.py"), str(project.install), "red", *args]
    done = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                          cwd=project.workspace.parent, timeout=900)
    assert done.returncode == 0, (done.stdout + done.stderr)[-4000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


class InstalledRun(mq.MergeRun):
    """The run is continued by a worker whose code is the install's."""

    def worker_command(self) -> list[str]:
        return [sys.executable, "-I", "-B", "-X", "utf8", str(ans.WORKER),
                str(self.project.install), str(self.project.install), str(self.calls_file)]


def test_the_installed_route_asks_and_merges_on_the_persons_answer(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: BO-4600i-1-vii
    # angle: reachability
    from types import SimpleNamespace

    from kernel.graphs import worker

    ans.prepare_environment(monkeypatch)
    project = sup.make_project(mq.private_install(shared_reference_layout, tmp_path), tmp_path)
    github = mq.make_github(project, monkeypatch)
    begun = worker.start_run(
        ["build-feature", _answers.AC_ID, "--workspace", str(project.workspace)],
        project.install, worker_command=ans.DEAD_WORKER)
    run_id = begun["run_id"]
    first = _driver(project, "start", str(project.workspace), run_id, str(project.settings))
    assert first["status"] == "waiting_host", first

    github.change(checks={name: "success" for name in mq.CHECKS})
    asked = _driver(project, "resume", run_id, json.dumps(
        {"event": "checks", "checks_done": 6, "checks_total": 6, "merged": False}))

    assert asked["status"] == "waiting_human", asked
    assert asked["gate"]["choices"] == mq.CHOICES, asked
    holder = SimpleNamespace(run_id=run_id, gate=None)
    run = InstalledRun(project, tmp_path / "user config" / "leafcutter", monkeypatch, holder)
    run.github, run.required = github, mq.CHECKS
    (question,) = run.listed()
    holder.gate = SimpleNamespace(interaction_id=question["interaction_id"])

    run.accepted({"choice_id": "merge"}, channel="atlas")

    assert run.settled() == "completed", run.record().failure
    assert [merge["number"] for merge in run.merges()] == [mq.NUMBER]
    assert len(run.merge_calls()) == 1, run.merge_calls()
