"""
MODULE: tests.kernel.integration.run_list._reading
GOAL: Ask the installed run command for the list and one status, keyed for the assertions.
BUSINESS CONTEXT: Every case enters through the command surface every caller uses.
ARCHITECTURE: Thin over tests.kernel.run_list_support; capsys-free variant for unittest classes.
"""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
from typing import Any

from kernel.standalone_agent.cli import main
from tests.kernel.run_list_support import ok


def entries(install: Path, capsys: Any) -> dict[str, dict[str, Any]]:
    """Return {run_id: list entry}."""
    listed = ok(["list"], install, capsys)["runs"]
    result = {entry["run_id"]: entry for entry in listed}
    assert len(result) == len(listed), "a run is listed twice"
    return result


def status_of(run_id: str, install: Path, capsys: Any) -> dict[str, Any]:
    """Return the status object of one run."""
    return ok(["status", run_id], install, capsys)


def quiet(argv: list[str], install: Path) -> dict[str, Any]:
    """Run a command that must succeed, outside pytest's capture fixtures."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(argv, install_root=install)
    assert code == 0, f"{argv} exited {code}: {out.getvalue()}"
    return json.loads(out.getvalue())


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [test-writer]: Command readers for the red-first tests. (#DK-900e-2-iv)
# ====================================================================
