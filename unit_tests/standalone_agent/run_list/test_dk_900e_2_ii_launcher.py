"""Red-first test of DK-900e-2-ii through the installed launcher."""

from __future__ import annotations

import json

import pytest

from kernel.contracts.enums import RunStatus
from tests.kernel.run_list_support import states, write_run
from unit_tests.standalone_agent.run_list._run_list_install import declared_log_root, launch

pytestmark = pytest.mark.shared_layout_mutator


def test_list_neither_fails_nor_leaves_the_unreadable_run_out(deployed, tmp_path):
    # covers: DK-900e-2-ii
    # angle: reachability
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    with declared_log_root(deployed, tmp_path / "durable" / "logs") as log_root:
        write_run(log_root, "gr-build-0301", RunStatus.COMPLETED)
        broken = write_run(log_root, "gr-plan-0207").run_dir("gr-plan-0207") / "run.json"
        broken.write_bytes(broken.read_bytes()[:40])
        done = launch(deployed, ["list"], checkout)
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert "Traceback" not in done.stderr
    listing = json.loads(done.stdout)
    assert states(listing) == {"gr-build-0301": "completed", "gr-plan-0207": None}
    markers = {entry["run_id"]: entry["markers"] for entry in listing["runs"]}
    assert markers == {"gr-build-0301": [], "gr-plan-0207": ["unreadable"]}
