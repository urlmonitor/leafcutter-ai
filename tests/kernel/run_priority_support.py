"""
MODULE: tests.kernel.run_priority_support
GOAL: A real, offline git repository holding acceptance criteria, and run records that name
    them (BO-4600f-2, -i, -ii).
BUSINESS CONTEXT: A run's priority is read from committed content of its branch, so the tests
    need real commits on real branches, never a faked reader.
ARCHITECTURE: The repository is the folder that holds the install (<project>/.leafcutter).
    Criteria files are written with yaml.safe_dump. The remote is an unreachable path.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import yaml

from kernel.contracts.enums import RunStatus
from tests.kernel.run_list_support import write_run

AC_STORE = "docs/acceptance-criteria"
RESUME_BRANCH = "ac/resume-skip-approved"
GONE_BRANCH = "ac/isolated-ba-evaluation"


def git(project: Path, *args: str) -> str:
    """Run git in the project and return its output."""
    done = subprocess.run(["git", "-C", str(project), *args], capture_output=True,
                          encoding="utf-8", check=False)
    assert done.returncode == 0, (args, done.stderr)
    return done.stdout


def put_criteria(project: Path, priorities: dict[str, str]) -> None:
    """Write one criteria file per id with its priority into the working tree."""
    for ac_id, priority in priorities.items():
        path = project / AC_STORE / "ui_experience" / f"{ac_id}.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {"id": ac_id, "title": f"Requirement {ac_id}", "component": "ui_experience",
                  "status": "active", "priority": priority}
        path.write_text(yaml.safe_dump(record, sort_keys=False), encoding="utf-8", newline="\n")


def ids(prefix: str, count: int) -> list[str]:
    """Return `count` criteria ids."""
    return [f"{prefix}-{number}" for number in range(1, count + 1)]


def commit(project: Path, message: str) -> None:
    """Commit everything in the working tree."""
    git(project, "add", "-A")
    git(project, "commit", "-q", "--allow-empty", "-m", message)


def make_repo(project: Path, main: dict[str, str],
              branches: dict[str, dict[str, str]] | None = None) -> Path:
    """Make a repository with criteria on main and, per branch, its own priorities."""
    project.mkdir(parents=True, exist_ok=True)
    git(project, "init", "-q", "-b", "main")
    for key, value in (("user.email", "list@example.invalid"), ("user.name", "List"),
                       ("core.autocrlf", "false"), ("core.hooksPath", "no-hooks")):
        git(project, "config", key, value)
    (project / ".gitignore").write_text(".leafcutter/\n", encoding="utf-8", newline="\n")
    put_criteria(project, main)
    commit(project, "criteria on main")
    git(project, "remote", "add", "origin", str(project.parent / "no such remote"))
    git(project, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(project, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    for branch, priorities in (branches or {}).items():
        git(project, "checkout", "-q", "-b", branch, "main")
        put_criteria(project, priorities)
        commit(project, f"criteria on {branch}")
        git(project, "checkout", "-q", "main")
    return project


def write_ranked(log_root: Path, run_id: str, started: str, ac_ids: list[str] | None,
                 status: RunStatus = RunStatus.RUNNING, *, branch: str = "main",
                 **extra: Any) -> None:
    """Write a run that started at `started` (ISO) and records `ac_ids`; None records none."""
    if ac_ids is not None:
        extra["ac_ids"] = ac_ids
    write_run(log_root, run_id, status, created_at=started, started_at=started, branch=branch,
              **extra)


def places(listing: dict[str, Any]) -> list[tuple[str, int]]:
    """Return (run_id, place) of the queued runs in the order the entries arrive."""
    return [(e["run_id"], e["queue_position"]) for e in listing["runs"]
            if e["queue_position"] is not None]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [test-writer]: Red-first support for run priority. (#BO-4600f-2)
# ====================================================================
