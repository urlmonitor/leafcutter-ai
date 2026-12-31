"""One run per test, started as `leafcutter run` starts it; its processes are ended afterwards."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.kernel.integration.build_run import _answers as build_answers
from tests.kernel.integration.build_run import _support as build
from tests.kernel.integration.build_run._support import install as build_install
from tests.kernel.integration.planning_run import _answers as plan_answers
from tests.kernel.integration.planning_run import _support as planning
from tests.kernel.integration.planning_run._support import install as planning_install
from tests.kernel.integration.run_continue import _support as sup
from tests.kernel.integration.run_start._support import clean_env

__all__ = ["build_install", "planning_install"]


def _plain_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """No agent session markers and no run-root override: the suite may run inside a session."""
    import os

    for name in set(os.environ) - set(clean_env()):
        monkeypatch.delenv(name)


@pytest.fixture
def build_run(build_install: Path, tmp_path: Path,
              monkeypatch: pytest.MonkeyPatch) -> Iterator:
    """Return a function that starts the build run of UXP-920a-1 and holds it at a place."""
    _plain_terminal(monkeypatch)
    made: list[sup.Run] = []

    def at(hang: str) -> sup.Run:
        project = build.make_project(build_install, tmp_path)
        run = sup.Run(project, "build", tmp_path, monkeypatch)
        made.append(run)
        run.start(["build-feature", build_answers.AC_ID, "--workspace", str(project.workspace)],
                  hang=hang)
        return run

    yield at
    for run in made:
        run.close()


@pytest.fixture
def planning_run(planning_install: Path, tmp_path: Path,
                 monkeypatch: pytest.MonkeyPatch) -> Iterator:
    """The same for a planning run."""
    _plain_terminal(monkeypatch)
    made: list[sup.Run] = []

    def at(hang: str) -> sup.Run:
        project = planning.make_project(planning_install, tmp_path)
        fields = {"text": plan_answers.REQUEST, "component": plan_answers.COMPONENT,
                  "flow": planning.FLOW, "nodes": list(planning.NODES)}
        request = tmp_path / "request.json"
        request.write_text(json.dumps(fields), encoding="utf-8")
        run = sup.Run(project, "planning", tmp_path, monkeypatch)
        made.append(run)
        run.start(["plan-feature", "--request", str(request), "--workspace",
                   str(project.workspace)], hang=hang)
        return run

    yield at
    for run in made:
        run.close()
