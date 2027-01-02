"""
MODULE: kernel.graphs.workspace_steps.drafts
GOAL: What both build specialists are told about the requirement, and how their proposal gets into
    the workspace and out of it again.
BUSINESS CONTEXT: DK-900b-1 / DK-1300a-1. A role proposes; this code checks the workspace again and
    writes exactly the proposed files.
ARCHITECTURE: Used by the test block and by the coder's step of the build run. A redraft first
    takes back the previous draft's files: the test writer may not replace an existing file.
"""

# criterion: DK-1300a-1
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from kernel.graphs.workspace_steps import models
from kernel.graphs.workspace_steps.env import RunEnv, StageStop
from kernel.graphs.workspace_steps.tree import Ledger, read_bytes
from kernel.standalone_agent.families.build_paths import is_permitted


def assignment(state: Mapping[str, Any]) -> dict[str, Any]:
    """What both build specialists are given about the requirement."""
    requirement = state["requirement"]
    return {"ac": state["ac_id"], "component": requirement["component"],
            "criteria": requirement["criteria"]}


def apply(env: RunEnv, state: Mapping[str, Any], node: str, attempt: int,
          names: list[str]) -> list[str]:
    """Write the proposed files into the workspace, after checking it again."""
    ledger = Ledger(env.run_dir, Path(state["workspace"]))
    ledger.verify(node)
    for name in names:
        data = read_bytes(models.draft_of(env, node, attempt, name))
        if data is None:
            raise StageStop(node, kind="output_rejected", code="proposal_missing",
                            remedy=f"the proposal names {name} but holds no such file")
        if not is_permitted(Path(state["workspace"]), name):
            raise StageStop(node, kind="output_rejected", code="proposal_not_permitted",
                            remedy=f"no role may propose {name}")
        ledger.write(node, name, data)
    return sorted(names)


def take_back(ledger: Ledger, node: str, paths: list[str]) -> None:
    """Remove the previous draft before the next one, unless someone else changed it."""
    left = ledger.take_back(node, paths)
    if left:
        raise StageStop(node, kind="workspace", code="run_files_changed", remedy=(
            f"the earlier draft was changed by someone else: {', '.join(left)}"))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-02 [python-coder]: Moved out of build_run.author_steps. (#DK-1300a-1)
# ====================================================================
