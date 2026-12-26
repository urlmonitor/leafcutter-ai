"""Red-first tests of DK-900e-3 and -3-i through the installed launcher of a consumer built
outside the source tree."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from kernel.contracts.enums import RunStatus
from kernel.persistence.run_store import FileRunStore
from tests.kernel.run_list_support import write_question, write_run, write_step
from unit_tests.standalone_agent.run_list._run_list_install import declared_log_root, launch

pytestmark = pytest.mark.shared_layout_mutator
PLAN = "gr-plan-0203"
DONE = "gr-build-0301"
QID = "question-0000000000000203"


def _set_status(store: FileRunStore, status: RunStatus) -> None:
    record = store.get_run(PLAN)
    store.update_run(record.model_copy(update={
        "status": status, "state_revision": record.state_revision + 1}))


def _start_wait(deployed: Path, cwd: Path) -> subprocess.Popen:
    """Start `leafcutter wait` and leave it running."""
    launcher = deployed / "bin" / ("leafcutter.cmd" if os.name == "nt" else "leafcutter")
    env = {k: v for k, v in os.environ.items()
           if k.upper() != "LEAFCUTTER_KERNEL_RUN_ROOT"}
    env.update(LEAFCUTTER_PYTHON=sys.executable, PYTHONUTF8="1")
    return subprocess.Popen(
        [str(launcher), "wait", PLAN], cwd=cwd, env=env, encoding="utf-8", errors="replace",
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def test_agent_session_is_woken_exactly_once_at_the_pause(deployed, tmp_path):
    # covers: DK-900e-3
    # angle: reachability
    with declared_log_root(deployed, tmp_path / "durable" / "logs") as log_root:
        store = write_run(log_root, PLAN)
        process = _start_wait(deployed, tmp_path)
        try:
            # a bounded look, not the proof: the object below must be the pause's
            with pytest.raises(subprocess.TimeoutExpired):
                process.wait(timeout=5)
            write_step(log_root, PLAN, "assemble_context", "passed")
            with pytest.raises(subprocess.TimeoutExpired):
                process.wait(timeout=2)
            write_question(store, PLAN, QID)
            _set_status(store, RunStatus.WAITING_HUMAN)
            out, err = process.communicate(timeout=60)
        finally:
            if process.poll() is None:  # end the wait itself, not only the launcher's shell
                _set_status(store, RunStatus.CANCELLED)
                try:
                    process.communicate(timeout=30)
                except subprocess.TimeoutExpired:
                    process.kill()
        assert process.returncode == 0, (out, err)
        lines = out.strip().splitlines()
        assert len(lines) == 1, out
        wake = json.loads(lines[0])
        assert (wake["run_id"], wake["status"]) == (PLAN, "waiting_human")
        assert [p["interaction_id"] for p in wake["pending_interactions"]] == [QID]


def test_wait_on_a_completed_run_returns_at_once_with_state_and_run_id(deployed, tmp_path):
    # covers: DK-900e-3-i
    # angle: reachability
    with declared_log_root(deployed, tmp_path / "durable" / "logs") as log_root:
        write_run(log_root, DONE, RunStatus.COMPLETED)
        # nothing changes the run, so only a check on entry lets this return (launch times out)
        done = launch(deployed, ["wait", DONE], tmp_path)
    assert done.returncode == 0, (done.stdout, done.stderr)
    wake = json.loads(done.stdout)
    assert (wake["run_id"], wake["status"]) == (DONE, "completed")
