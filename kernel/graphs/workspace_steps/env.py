"""
MODULE: kernel.graphs.workspace_steps.env
GOAL: What every step is handed besides its state, and the exception that stops one.
BUSINESS CONTEXT: DK-900b-1 / DK-1300a-1. Every stop names its real reason.
ARCHITECTURE: Data only; importable without LangGraph. RunEnv is rebuilt on every drive from the
    install root and is not checkpointed.
"""

# criterion: DK-1300a-1
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kernel.persistence.base import RunStorePort

AC_ROOT = "docs/acceptance-criteria"
#: Where an author may publish, below the workspace; the folder ignores itself in git and is
#: emptied right after each model step, so no gate or hook ever scans a draft.
DRAFTS = ".build-runs"
#: What a person can choose after a gate refused again.
CHOICES = ("retry", "redraft", "cancel")


class StageStop(Exception):
    """A step that cannot go on: the failure to record on the run."""

    def __init__(
        self, node: str, *, kind: str, code: str, remedy: str, restartable: bool = True,
        step_answer: str | None = None, model_called: bool = False,
        usage: Sequence[Any] = (),
    ) -> None:
        """Keep what the failure record needs."""
        super().__init__(f"{node}: {code}: {remedy}")
        self.node = node
        self.kind = kind
        self.code = code
        self.remedy = remedy
        self.restartable = restartable
        self.step_answer = step_answer
        self.model_called = model_called
        self.usage = list(usage)


@dataclass(frozen=True)
class RunEnv:
    """One drive of one run."""

    run_id: str
    install_root: Path
    store: RunStorePort
    run_dir: Path

    def work(self, name: str) -> Path:
        """Return a file of the run's own working folder, outside every workspace."""
        return self.run_dir / "work" / name


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-02 [python-coder]: Moved out of build_run.request and build_run.state. (#DK-1300a-1)
# ====================================================================
