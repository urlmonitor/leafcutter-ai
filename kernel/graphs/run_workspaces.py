"""
MODULE: kernel.graphs.run_workspaces
GOAL: Give every recorded workspace of a run the state the workspace maker answers for it.
BUSINESS CONTEXT: BO-4600f-3. A person must see where each piece of work is being done; reading
    that must never make, change or clear a workspace.
ARCHITECTURE: Kind, slug, branch and folder come from the run record; the state comes from at
    most one read-only `list` call of <install>/scripts/worktree.py per MakerStates object. The
    maker's state words are mapped here and nowhere else.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any

from kernel.persistence.base import RecordedWorkspace

logger = logging.getLogger(__name__)

_STATE_OF_MAKER = {"ready": "ready", "incomplete": "creating", "half-cleared": "clearing"}
_TIMEOUT_SECONDS = 60


class MakerStates:
    """The maker's list answer, asked for once and only when a workspace needs it."""

    def __init__(self, install_root: Path) -> None:
        """Bind to the workspace maker of an install."""
        self.install_root = install_root
        self._answer: tuple[dict[tuple[str, str], Any] | None, str | None] | None = None

    def _ask(self) -> tuple[dict[tuple[str, str], Any] | None, str | None]:
        """Return ({(kind, slug): maker state}, None) or (None, why the maker cannot say)."""
        script = self.install_root / "scripts" / "worktree.py"
        try:
            done = subprocess.run(
                [sys.executable, str(script), "list"], cwd=self.install_root.parent,
                capture_output=True, encoding="utf-8", errors="replace",
                stdin=subprocess.DEVNULL, timeout=_TIMEOUT_SECONDS, check=False,
            )
            answer = json.loads(done.stdout)
            if done.returncode != 0 or answer["status"] != "ok":
                why = f"the workspace maker answered {answer['status']}: {answer.get('message')}"
                logger.warning("%s", why)
                return None, why
            return {(w["kind"], w["slug"]): w["state"] for w in answer["workspaces"]}, None
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
            logger.warning("cannot ask the workspace maker %s: %s", script, exc)
            return None, f"the workspace maker could not be asked: {exc}"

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
# ====================================================================
