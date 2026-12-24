"""
MODULE: kernel.graphs.cli
GOAL: The argument surface of the run command: one JSON object on stdout and a fixed exit code.
BUSINESS CONTEXT: DK-900e-2. The same operation returns the same object for every caller.
ARCHITECTURE: Built from the one command table of kernel.graphs.run_control. Exit codes: 0 the
    command was served, 2 it was refused with {reason: {code, text}}.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from kernel.graphs import run_control
from kernel.graphs.run_control import COMMANDS, Refusal

_EXIT_SUCCESS = 0
_EXIT_REFUSED = 2


def _run(argv: list[str], install_root: Path) -> dict[str, Any]:
    """Check argv against the command table and run the command."""
    name = argv[0] if argv else ""
    if name not in COMMANDS:
        raise Refusal("unknown_command", f"'{name}' is not a command of this install.")
    wanted = COMMANDS[name]["arguments"]
    if len(argv) - 1 != len(wanted):
        raise Refusal("usage", f"'{name}' takes: {' '.join(wanted) or 'no argument'}.")
    if name == "list":
        return run_control.list_runs(install_root)
    return run_control.run_status(install_root, argv[1])


def main(argv: list[str], *, install_root: Path) -> int:
    """Run one command of the run command surface.

    Args:
        argv: The command name followed by its arguments.
        install_root: The deployed .leafcutter install root.

    Returns:
        int: 0 when served, 2 when refused.
    """
    try:
        answer, code = _run(argv, Path(install_root)), _EXIT_SUCCESS
    except Refusal as exc:
        sys.stderr.write(f"refused: {exc.text}\n")
        answer, code = {"reason": {"code": exc.code, "text": exc.text}}, _EXIT_REFUSED
    sys.stdout.write(json.dumps(answer) + "\n")
    return code


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder]: list and status over the one command table. (#DK-900e-2)
# ====================================================================
