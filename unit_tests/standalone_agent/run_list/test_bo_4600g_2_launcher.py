"""Red-first reachability test of BO-4600g-2 through the installed launcher."""

from __future__ import annotations

import json

import pytest

from kernel.contracts.enums import RunStatus
from tests.kernel.integration.run_list._last_change import change, moment, stored
from tests.kernel.run_list_support import write_run
from unit_tests.standalone_agent.run_list._run_list_install import declared_log_root, launch

pytestmark = pytest.mark.shared_layout_mutator
CANCELLED = "wf_7d736c0d-ece"
OLD = "wf_799e0215-411"
CHANGE = {"by": "person", "channel": "atlas", "at": "2026-12-22T07:54:42Z",
          "why": "cancelled by the person"}


def test_launcher_status_reports_the_last_change(deployed, tmp_path):
    # covers: BO-4600g-2
    # angle: reachability
    """bin/leafcutter status reports a recorded cancel, and null for a run without the field."""
    with declared_log_root(deployed, tmp_path / "durable" / "logs") as log_root:
        write_run(log_root, CANCELLED, RunStatus.CANCELLED, last_status_change=CHANGE,
                  cancel={"by": "user", "at": "2026-12-22T07:54:42Z"})
        write_run(log_root, OLD, RunStatus.COMPLETED)
        old = stored(log_root, OLD)
        old.pop("last_status_change", None)  # as a run recorded before the field
        (log_root / "runs" / OLD / "run.json").write_text(json.dumps(old), encoding="utf-8")

        from kernel.graphs.cli import COMMANDS

        assert "status" in COMMANDS
        answers = {}
        for run_id in (CANCELLED, OLD):
            done = launch(deployed, ["status", run_id], tmp_path)
            assert done.returncode == 0, (done.stdout, done.stderr)
            answers[run_id] = json.loads(done.stdout)

    cancelled = answers[CANCELLED]
    assert "last_status_change" in cancelled, cancelled
    assert cancelled["status"] == "cancelled", cancelled
    assert change(cancelled["last_status_change"]) == (
        "person", "atlas", moment(7, 54, 42), "cancelled by the person")
    assert answers[OLD]["status"] == "completed", answers[OLD]
    assert "last_status_change" in answers[OLD]
    assert answers[OLD]["last_status_change"] is None
