"""
MODULE: kernel.graphs.resuming.workspace
GOAL: Make sure the workspace of a run is there and on the run's branch before a step runs again.
BUSINESS CONTEXT: ADR-084 section 9.4. The interrupted step writes into the workspace, which may
    have been cleared, half made or switched since the process died.
ARCHITECTURE: `check` reads only and is what `resume` refuses with. `ensure` is what the new
    process does: a workspace the maker knows (scripts/worktree.py `locate`) is asked for again
    (`ensure`); a folder of the person's own is only checked. Both are argument lists, no shell.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_GIT_SECONDS = 60
_MAKER_SECONDS = 1800


class WorkspaceUnavailable(ValueError):
    """The workspace cannot take the interrupted step; the text says why."""


def _branch_of(workspace: Path) -> str:
    """Return the branch the workspace is on."""
    try:
        done = subprocess.run(
            ["git", "-C", str(workspace), "branch", "--show-current"], capture_output=True,
            encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=_GIT_SECONDS,
            check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("git did not run in %s: %s", workspace, exc)
        message = f"git cannot be run in the workspace {workspace}: {exc}"
        raise WorkspaceUnavailable(message) from exc
    if done.returncode != 0:
        message = f"the workspace {workspace} is no git work tree: {done.stderr.strip()[-300:]}"
        raise WorkspaceUnavailable(message)
    return done.stdout.strip()


def check(workspace: Path, branch: str | None) -> None:
    """Require the run's folder and, where the run recorded one, its branch.

    Raises:
        WorkspaceUnavailable: Saying what is wrong. Nothing is changed.
    """
    if not workspace.is_dir():
        message = f"the workspace {workspace} of the run is not there"
        raise WorkspaceUnavailable(message)
    on = _branch_of(workspace)
    if branch and on != branch:
        message = (f"the workspace {workspace} is on {on or 'no branch'}; "
                   f"the run was started on {branch}")
        raise WorkspaceUnavailable(message)


def _maker(install_root: Path, arguments: list[str]) -> dict[str, Any]:
    """Return the workspace maker's one answer object."""
    script = install_root / "scripts" / "worktree.py"
    try:
        done = subprocess.run(
            [sys.executable, str(script), *arguments], cwd=install_root.parent,
            capture_output=True, encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL, timeout=_MAKER_SECONDS, check=False)
        answer = json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        logger.warning("cannot ask the workspace maker %s: %s", script, exc)
        message = f"the workspace maker could not be asked: {exc}"
        raise WorkspaceUnavailable(message) from exc
    if not isinstance(answer, dict):
        message = "the workspace maker gave no answer object"
        raise WorkspaceUnavailable(message)
    return answer


def _refused(answer: dict[str, Any]) -> WorkspaceUnavailable:
    return WorkspaceUnavailable(
        f"the workspace maker answered {answer.get('code')}: {answer.get('message')}")


def ensure(install_root: Path, workspace: Path, branch: str | None) -> None:
    """Have the workspace ready again, then check it.

    Raises:
        WorkspaceUnavailable: If it is gone, on another branch or the maker refuses it.
    """
    check(workspace, branch)
    if not (install_root / "scripts" / "worktree.py").is_file():
        return
    located = _maker(install_root, ["locate", "--path", str(workspace)])
    if located.get("code") == "NOT_FOUND":
        return  # not a workspace the maker made
    marker = located.get("marker")
    if located.get("status") != "ok" or not isinstance(marker, dict):
        raise _refused(located)
    arguments = ["ensure", "--kind", str(marker.get("kind")), "--slug", str(marker.get("slug"))]
    if marker.get("project_root"):
        project = os.path.normpath(os.path.join(workspace, str(marker["project_root"])))
        arguments += ["--repo-root", project]
    answer = _maker(install_root, arguments)
    if answer.get("status") != "ok":
        raise _refused(answer)
    check(workspace, branch)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: The workspace check before the interrupted step. (#DK-900f-2)
# ====================================================================
