"""Red-first reachability test of BO-4600f-3 through the installed launcher."""

from __future__ import annotations

import json

import pytest

from kernel.contracts.enums import RunStatus
from tests.kernel.run_list_support import set_maker_answer, write_run
from unit_tests.standalone_agent.run_list._run_list_install import declared_log_root, launch, restored

pytestmark = pytest.mark.shared_layout_mutator
FINALIZE = "fin-atlas-localhost-bind-20261222"


def test_launcher_list_and_status_name_the_workspaces(deployed, tmp_path):
    # covers: BO-4600f-3
    # angle: reachability
    """bin/leafcutter list and status name both cleared workspaces of the finalize run."""
    workspaces = [
        {"kind": "ac", "slug": "atlas-localhost-bind", "branch": "ac/atlas-localhost-bind",
         "path": str(tmp_path / "folder-one")},
        {"kind": "scratch", "slug": "finalize-copy", "branch": None,
         "path": str(tmp_path / "folder-two")},
    ]
    expected = [dict(w, state="cleared", state_reason=None) for w in workspaces]
    scripts = deployed / "scripts"
    with declared_log_root(deployed, tmp_path / "durable" / "logs") as log_root, \
            restored(scripts / "worktree.py"), restored(scripts / "maker_answer.json"), \
            restored(scripts / "maker_calls.jsonl"):
        write_run(log_root, FINALIZE, RunStatus.COMPLETED, workspaces=workspaces)
        set_maker_answer(scripts, [])
        listed = launch(deployed, ["list"], tmp_path)
        assert listed.returncode == 0, (listed.stdout, listed.stderr)

        from kernel.graphs.cli import COMMANDS

        assert {"list", "status"} <= set(COMMANDS)
        status = launch(deployed, ["status", FINALIZE], tmp_path)
        assert status.returncode == 0, (status.stdout, status.stderr)
        entry, = json.loads(listed.stdout)["runs"]
        assert entry["workspaces"] == expected
        assert json.loads(status.stdout)["workspaces"] == expected
