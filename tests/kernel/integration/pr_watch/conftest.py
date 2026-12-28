"""The fixtures of the pull-request watching tests: one waiting build run, fresh for each test."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from tests.kernel.integration.build_run import _support as build
from tests.kernel.integration.build_run._support import install
from tests.kernel.integration.pr_watch import _support as sup
from tests.kernel.integration.run_feedback import _gh_stand_in as gh

__all__ = ["install", "settings", "waiting"]

_WAITING: dict = {}


@pytest.fixture
def waiting(install, tmp_path_factory, monkeypatch) -> Any:
    """A real build run that opened pull request 301 and waits for its checks."""
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    if install not in _WAITING:
        base = tmp_path_factory.mktemp("pr-watch")
        with pytest.MonkeyPatch.context() as patch:
            project = build.make_project(install, base)
            build.scenario(project, patch)
            assert build.start(project).status == "waiting_host", project.record().failure
        saved = base / "saved-run"
        shutil.copytree(project.log_root, saved)
        _WAITING[install] = project, saved
    project, saved = _WAITING[install]
    (project.install / "config" / "knowledge_sink.json").write_text(
        json.dumps({"operational_log_root": str(project.log_root)}), encoding="utf-8")
    github = gh.install(monkeypatch, project.workspace.parent)
    run = sup.Waiting(project, github, saved)
    run.restore()
    run.show()
    try:
        yield run
    finally:
        sup.kill_left(run)


@pytest.fixture
def settings(waiting) -> Any:
    """Write `github_delivery` of the project the install belongs to; put the files back after."""
    derived = waiting.install / "derived_skills_config.json"
    own = waiting.install.parent / ".claude" / "skills_config.json"
    before = {path: path.read_bytes() if path.is_file() else None for path in (derived, own)}

    def write(delivery: Any) -> None:
        derived.unlink(missing_ok=True)
        own.parent.mkdir(exist_ok=True)
        own.write_text(json.dumps({"github_delivery": delivery}), encoding="utf-8")

    yield write
    for path, content in before.items():
        Path(path).unlink(missing_ok=True)
        if content is not None:
            path.write_bytes(content)
