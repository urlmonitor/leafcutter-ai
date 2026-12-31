"""
MODULE: kernel.graphs.run_list.step_records
GOAL: Read the step-run records of a run, in the order they were written.
BUSINESS CONTEXT: DK-900e-2. `status` and `result` show the same steps.
ARCHITECTURE: Reads run-store files only. Moved out of kernel.graphs.run_control, which re-exports
    `recorded_steps`.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from kernel.persistence.fsutil import read_text_or_none
from kernel.persistence.step_run import CALL_STARTED

logger = logging.getLogger(__name__)


def _step(path: Path) -> dict[str, Any] | None:
    """Read one step-run record; an unreadable one has no outcome, a removed one is None."""
    node_id = path.parent.parent.name
    try:
        text = read_text_or_none(path)
        if text is None:
            return None
        data = json.loads(text)
        return {"node_id": data["node_id"], "node_kind": data.get("node_kind"),
                "attempt": path.parent.name, "outcome": data["outcome"],
                "seq": data.get("seq", 0)}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("cannot read step record %s: %s", path, exc)
        return {"node_id": node_id, "node_kind": None, "attempt": path.parent.name,
                "outcome": None}


def recorded_steps(run_dir: Path) -> list[dict[str, Any]]:
    """Return the step-run records of a run in the order they were written."""
    paths = sorted(run_dir.glob("*/attempt-*/result.json"),
                   key=lambda p: (p.stat().st_mtime_ns, p.as_posix()))
    found = [step for path in paths if (step := _step(path)) is not None]
    steps = sorted(found, key=lambda step: step.get("seq", 0))
    return [{key: value for key, value in step.items() if key != "seq"} for step in steps
            if step["outcome"] != CALL_STARTED]  # a launched call without a result is no step


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [frontend-coder]: Moved out of kernel.graphs.run_control. (#BO-4600f-5)
# - 2026-12-26 [python-coder]: A launched call without a result is not listed as a step.
#   (#DK-900c-1-i)
# ====================================================================
