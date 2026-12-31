"""The terminal cancel of a build run. Not a test module."""

from __future__ import annotations

import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

from tests.kernel.integration.planning_run.answer import _race


def cancel_command(install: Path, config_dir: Path, run_id: str) -> tuple[int, dict[str, Any]]:
    """The real `cancel` command, confirmed at the terminal."""
    from kernel.graphs import cli

    proof = _race.cancel_proof(config_dir, run_id)
    out = io.StringIO()
    with redirect_stdout(out):
        code = cli.main(["cancel", run_id, "--channel", "terminal", "--proof", proof],
                        install_root=install, config_dir=config_dir)
    return code, json.loads(out.getvalue().strip().splitlines()[-1])
