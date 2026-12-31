"""DK-900b-1: a caller names the one commit the review step may send (--expect-head).

The push is exercised on a real repository and bare origin without gh, so it runs everywhere.
"""

from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = REPO_ROOT / "templates" / "scripts"
BRANCH = "feature/demo"


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                          cwd=cwd, capture_output=True, encoding="utf-8", check=True)
    return done.stdout.strip()


def _commit(workspace: Path, message: str) -> str:
    _git(workspace, "commit", "-q", "--allow-empty", "-m", message)
    return _git(workspace, "rev-parse", "HEAD")


@pytest.fixture
def step(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    return importlib.import_module("open_pr")


@pytest.fixture
def repositories(tmp_path: Path) -> tuple[Path, Path]:
    origin, workspace = tmp_path / "origin.git", tmp_path / "workspace"
    origin.mkdir()
    workspace.mkdir()
    _git(origin, "init", "-q", "--bare")
    _git(workspace, "init", "-q", "-b", BRANCH)
    _git(workspace, "remote", "add", "origin", str(origin))
    return workspace, origin


def _session(step, workspace: Path, expected: str):
    session = step.Session(step.load_contract(), dict(os.environ))
    session.workspace, session.head, session.expect_head = workspace, BRANCH, expected
    return session


def test_the_named_commit_is_what_arrives_on_the_remote(step, repositories):
    # covers: DK-900b-1
    # angle: real_artifact
    workspace, origin = repositories
    built = _commit(workspace, "built")

    step._push(_session(step, workspace, built))

    assert _git(origin, "rev-parse", f"refs/heads/{BRANCH}") == built


def test_another_head_than_the_named_commit_is_refused_and_nothing_is_sent(step, repositories):
    # covers: DK-900b-1
    # angle: boundary
    workspace, origin = repositories
    built = _commit(workspace, "built")
    _commit(workspace, "a person's commit")

    with pytest.raises(step.StepError) as refused:
        step._push(_session(step, workspace, built))

    assert refused.value.code == "policy_head_moved"
    assert _git(origin, "for-each-ref") == ""


def test_the_command_line_takes_the_option(tmp_path):
    # covers: DK-900b-1
    # angle: reachability
    command = [sys.executable, str(SCRIPTS / "open_pr.py"), "--workspace", str(tmp_path / "none"),
               "--expect-head", "0" * 40]

    done = subprocess.run(command, capture_output=True, encoding="utf-8", check=False, timeout=60)

    assert json.loads(done.stdout)["reason_code"] == "policy_workspace_invalid"
