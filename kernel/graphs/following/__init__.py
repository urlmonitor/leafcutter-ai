"""
MODULE: kernel.graphs.following
GOAL: The run command's two ways to follow a run: `wait` for its next stop and `result`.
BUSINESS CONTEXT: DK-900e-3, DK-900e-5. A session that started a run is told once when it needs
    someone or stops, and every caller reads the same outcome, without a model polling it.
ARCHITECTURE: Read only over the run store; kernel.graphs.cli dispatches the two commands here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from kernel.graphs.following.result import read_result
from kernel.graphs.following.wait import wait_for_stop

COMMANDS = {"wait": wait_for_stop, "result": read_result}


def serve(name: str, install_root: Path, run_id: str) -> dict[str, Any]:
    """Run one of the two commands and return its one JSON object.

    Args:
        name: "wait" or "result".
        install_root: The deployed .leafcutter install root.
        run_id: The run.

    Returns:
        dict: The command's answer.

    Raises:
        Refusal: If there is no such run, its records cannot be read or the run root cannot be
            resolved.
    """
    return COMMANDS[name](install_root, run_id)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: wait and result. (#DK-900e-3) (#DK-900e-5)
# ====================================================================
