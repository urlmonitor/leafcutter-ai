"""
MODULE: kernel.graphs.run_workspaces
GOAL: Ask the workspace maker which workspace a starting run is in, and give every recorded
    workspace of a run the state the maker answers for it.
BUSINESS CONTEXT: BO-4600f-3. A person must see where each piece of work is being done; reading
    that must never make, change or clear a workspace.
ARCHITECTURE: Every call of <install>/scripts/worktree.py only reads and is bounded in time. A
    starting run asks `locate`, and `list` for a partly made or half-cleared workspace. For a reader, kind,
    slug, branch and folder come from the run record and the state from at most one `list` call
    per MakerStates object. The maker's state words are mapped here and nowhere else.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from kernel.persistence.base import RecordedWorkspace

logger = logging.getLogger(__name__)

_STATE_OF_MAKER = {"ready": "ready", "incomplete": "creating", "half-cleared": "clearing"}
_LOCATE_SECONDS = 60
"""The limit of each maker call of a starting run; a miss is never made good."""
_READ_SECONDS = 15
"""The limit of the maker call of `list` and `status`: a reader (Atlas) gives up after 30 s."""
_ERROR_TAIL = 400


def _ask_maker(install_root: Path, arguments: list[str], seconds: float) -> tuple[Any, str | None]:
    """Return (the maker's answer, None) or (None, why it could not be asked).

    Its output goes to files, not pipes: a git process the maker leaves behind would hold a
    pipe open and the time limit would not end the wait.
    """
    script = install_root / "scripts" / "worktree.py"
    code: int | None = None
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            code = subprocess.run(
                [sys.executable, "-B", str(script), *arguments], cwd=install_root.parent,
                stdout=out, stderr=err, stdin=subprocess.DEVNULL, timeout=seconds,
                check=False).returncode
            out.seek(0)
            answer = json.loads(out.read().decode("utf-8", errors="replace"))
            return {**answer, "exit_code": code} if isinstance(answer, dict) else answer, None
        except (OSError, subprocess.SubprocessError, ValueError, RecursionError) as exc:
            err.seek(0)
            tail = err.read().decode("utf-8", errors="replace").strip()[-_ERROR_TAIL:]
            what = (f"no answer within {seconds:g} s" if isinstance(exc, subprocess.TimeoutExpired)
                    else f"{type(exc).__name__}: {exc}")
            why = f"{what} (exit code {code}; error output: {tail or 'none'})"
            logger.warning("cannot ask the workspace maker %s %s: %s", script, arguments[0], why)
            return None, why


def _listed_at(install_root: Path, folder: Path) -> dict[str, Any] | None:
    """Return the `list` entry whose folder is exactly `folder`, as an ok answer, or None.

    `locate` does not name a partly made or half-cleared workspace, which `list` does.
    """
    answer, _ = _ask_maker(install_root, ["list"], _LOCATE_SECONDS)
    entries = answer.get("workspaces") if isinstance(answer, dict) else None
    if not isinstance(entries, list) or answer.get("status") != "ok":
        return None
    wanted = os.path.normcase(os.path.realpath(folder))
    return next((
        {**entry, "status": "ok"} for entry in entries
        if isinstance(entry, dict) and isinstance(entry.get("workspace_path"), str)
        and os.path.normcase(os.path.realpath(entry["workspace_path"])) == wanted), None)


def locate(install_root: Path, folder: Path) -> dict[str, Any] | None:
    """Return the maker's ok answer for the workspace `folder`, or None, logging why."""
    answer, why = _ask_maker(install_root, ["locate", "--path", str(folder)], _LOCATE_SECONDS)
    if why is not None:
        logger.warning("workspace %s is not recorded: the workspace maker could not be asked: %s",
                       folder, why)
        return None
    said = answer if isinstance(answer, dict) else {}
    marker = said.get("marker")
    half_cleared = isinstance(marker, dict) and marker.get("state") == "half-cleared"
    if said.get("status") == "ok" and not half_cleared:
        return said
    listed = None
    if half_cleared or said.get("code") == "INCOMPLETE":
        listed = _listed_at(install_root, folder)
    if listed is None:
        code = "HALF_CLEARED, and list does not name it" if half_cleared else said.get("code")
        logger.warning("workspace %s is not recorded: the workspace maker answered %s: %s "
                       "(exit code %s)", folder, code, said.get("message"), said.get("exit_code"))
    return listed


class MakerStates:
    """The maker's list answer, asked for once and only when a workspace needs it."""

    def __init__(self, install_root: Path) -> None:
        """Bind to the workspace maker of an install."""
        self.install_root = install_root
        self._answer: tuple[dict[tuple[str, str], Any] | None, str | None] | None = None

    def _ask(self) -> tuple[dict[tuple[str, str], Any] | None, str | None]:
        """Return ({(kind, slug): maker state}, None) or (None, why the maker cannot say)."""
        answer, why = _ask_maker(self.install_root, ["list"], _READ_SECONDS)
        if why is not None:
            return None, f"the workspace maker could not be asked: {why}"
        try:
            if answer["exit_code"] != 0 or answer["status"] != "ok":
                why = f"the workspace maker answered {answer['status']}: {answer.get('message')}"
                logger.warning("%s", why)
                return None, why
            states = {(w["kind"], w["slug"]): w["state"] for w in answer["workspaces"]}
        except (KeyError, TypeError) as exc:
            why = f"{type(exc).__name__}: {exc}"
            logger.warning("the workspace maker's list answer cannot be read: %s", why)
            return None, f"the workspace maker could not be asked: {why}"
        return states, None

    def state_of(self, workspace: RecordedWorkspace) -> tuple[str | None, str | None]:
        """Return (state, None) or (None, reason) for one recorded workspace."""
        if self._answer is None:
            self._answer = self._ask()
        listed, why = self._answer
        if listed is None:
            return None, why
        key = (workspace.kind, workspace.slug)
        if key not in listed:
            return "cleared", None
        state = _STATE_OF_MAKER.get(str(listed[key]))
        if state is None:
            return None, f"the workspace maker gave the unknown state {listed[key]!r}"
        return state, None


def describe_workspaces(
    recorded: list[RecordedWorkspace] | None, maker: MakerStates
) -> list[dict[str, Any]]:
    """Return the recorded workspaces, in their order, each with state and state_reason."""
    described = []
    for workspace in recorded or []:
        state, reason = maker.state_of(workspace)
        described.append({**workspace.model_dump(mode="json"), "state": state,
                          "state_reason": reason})
    return described


def first_branch(workspaces: list[dict[str, Any]]) -> str | None:
    """Return the branch of the first workspace that has one."""
    return next((w["branch"] for w in workspaces if w["branch"]), None)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder]: One read-only maker call per answer; a maker that cannot say
#   gives state null with a reason, never cleared. (#BO-4600f-3)
# - 2026-12-27 [python-coder]: A starting run asks `locate` for its workspace. (#BO-4600f-3)
# - 2026-12-27 [python-coder]: A partly made workspace is taken from `list`; a reader waits
#   at most 15 s for the maker. (#BO-4600f-3)
# ====================================================================
