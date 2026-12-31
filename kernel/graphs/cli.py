"""
MODULE: kernel.graphs.cli
GOAL: The argument surface of the run command: one JSON object on stdout and a fixed exit code.
BUSINESS CONTEXT: DK-900e-2, DK-900e-1. The same operation returns the same object for every
    caller.
ARCHITECTURE: Built from the one command table of kernel.graphs.run_control. Exit codes: 0 the
    command was served, 2 it was refused with {reason: {code, text}}. `run` is served by
    kernel.graphs.worker, `answer`, `submit`, `relay` and `cancel` by kernel.graphs.answering,
    `wait` and `result` by kernel.graphs.following, `resume` by kernel.graphs.resuming,
    `index-status` by kernel.graphs.run_index (an unavailable index is still served: exit 0). Only a
    Python caller can pass routes, a worker command, a console, a config folder or a clock; no
    option, variable or file of an install can.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from kernel.graphs import following, run_control, worker
from kernel.graphs.answering import commands as answering
from kernel.graphs.answering.dialogue import Console, visible
from kernel.graphs.resuming import command as resuming
from kernel.graphs.routes import Route
from kernel.graphs.run_control import COMMANDS, Refusal

# criterion: DK-900e-2-iii
_EXIT_SUCCESS = 0
_EXIT_REFUSED = 2


def _run(
    argv: list[str], install_root: Path, routes: Mapping[str, Route] | None,
    worker_command: Sequence[str] | None, seams: Mapping[str, Any],
) -> dict[str, Any]:
    """Check argv against the command table and run the command."""
    name = argv[0] if argv else ""
    if name not in COMMANDS:
        raise Refusal("unknown_command", f"'{name}' is not a command of this install.")
    if name == "run":
        return worker.start_run(argv[1:], install_root, routes, worker_command)
    if name in answering.ANSWER_COMMANDS:
        return answering.run(name, argv[1:], install_root, routes=routes,
                             worker_command=worker_command, **seams)
    wanted = COMMANDS[name]["arguments"]
    if len(argv) - 1 != len(wanted):
        raise Refusal("usage", f"'{name}' takes: {' '.join(wanted) or 'no argument'}.")
    if name == "list":
        return run_control.list_runs(install_root)
    if name == "index-status":
        from kernel.graphs.run_index.probe import index_status  # noqa: PLC0415  (lazy by design)

        return index_status(install_root)
    if name == "resume":
        return resuming.resume(install_root, argv[1], routes, worker_command)
    if name in following.COMMANDS:
        return following.serve(name, install_root, argv[1])
    return run_control.run_status(install_root, argv[1])


def main(
    argv: list[str], *, install_root: Path, routes: Mapping[str, Route] | None = None,
    worker_command: Sequence[str] | None = None, console: Console | None = None,
    config_dir: Path | None = None, clock: Callable[[], datetime] | None = None,
) -> int:
    """Run one command of the run command surface.

    Args:
        argv: The command name followed by its arguments.
        install_root: The deployed .leafcutter install root.
        routes: The route registry of `run`; the installed one when None.
        worker_command: What `run` starts as the run's process; the install's worker when None.
        console: Where `answer` talks with the person; the process's terminal when None.
        config_dir: The folder of the answer key; the user's own when None.
        clock: The source of recorded times; the system's when None.

    Returns:
        int: 0 when served, 2 when refused.
    """
    try:
        seams = {"console": console, "config_dir": config_dir, "clock": clock}
        answer = _run(argv, Path(install_root), routes, worker_command, seams)
        code = _EXIT_SUCCESS
    except Refusal as exc:
        sys.stderr.write(f"refused: {visible(exc.text)}\n")
        answer = {"reason": {"code": exc.code, "text": exc.text, **exc.details}}
        code = _EXIT_REFUSED
    sys.stdout.write(json.dumps(answer) + "\n")
    return code


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [python-coder]: index-status. (#DK-900e-2-iii)
# - 2026-12-26 [python-coder]: resume. (#DK-900f-2)
# - 2026-12-25 [python-coder]: wait and result. (#DK-900e-3) (#DK-900e-5)
# - 2026-12-25 [python-coder]: answer, submit and cancel. (#DK-900f-1)
# - 2026-12-25 [python-coder]: run starts a route in its own process. (#DK-900e-1)
# - 2026-12-24 [python-coder]: list and status over the one command table. (#DK-900e-2)
# ====================================================================
