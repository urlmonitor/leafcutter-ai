"""DK-900f-2: each guard that keeps a second process off a run, one test that fails without it."""

from __future__ import annotations

import subprocess
from types import SimpleNamespace
from typing import Any

import pytest

from kernel.contracts.enums import RunStatus
from kernel.graphs.resuming import continuation, handover, liveness
from kernel.persistence.fsutil import file_lock
from tests.kernel.integration.run_continue import _support as sup
from tests.kernel.run_list_support import make_install, write_run

pytestmark = pytest.mark.shared_layout_reader

RUN = "gr-build-0001"
#: A workspace maker that notes what it is asked and knows every workspace.
_MAKER = """import json, pathlib, sys
log = pathlib.Path(__file__).with_name("asked.log")
with log.open("a", encoding="utf-8") as handle:
    handle.write(sys.argv[1] + "\\n")
marker = {"kind": "fastlane", "slug": "x"}
print(json.dumps({"status": "ok", "marker": marker}))
"""


def test_a_run_that_has_a_process_is_not_owned_by_a_second_one(tmp_path, monkeypatch):
    # covers: DK-900f-2-i
    # angle: failure
    monkeypatch.setattr(liveness, "_PROCESS_WAIT_SECONDS", 0.3)

    with liveness.own_run(tmp_path):
        assert liveness.held(tmp_path / liveness.PROCESS_LOCK)
        with pytest.raises(liveness.Taken), liveness.own_run(tmp_path):
            pytest.fail("a second process owns the run")


def test_a_held_start_hold_can_still_be_read(tmp_path):
    # covers: DK-900f-2-i
    # angle: boundary
    path = tmp_path / liveness.START_CHILD

    with handover.holding(path, 1):
        assert path.read_bytes() == b"", "whoever copies the run's folder can read it"
        assert handover.held(path, 0)
        with pytest.raises(TimeoutError), handover.holding(path, 0.2):
            pytest.fail("held twice")

    assert not handover.held(path, 0)


def test_a_run_whose_graph_is_being_driven_is_not_started_again(build_run):
    # covers: DK-900f-2-i
    # angle: failure
    run = build_run(sup.GREEN_GATE)
    run.kill()
    run.hold_at(None)

    with file_lock(run.run_dir() / liveness.DRIVE_LOCK):
        code, refused = run.command("resume", run.run_id)

    assert (code, refused["reason"]["code"]) == (2, "run_still_running"), refused
    assert len(run.starts()) == 1


def _continued(tmp_path, status: RunStatus) -> tuple[list[str], object]:
    """Run the new process's continue step for a stored run; return what it did, in order."""
    install, log_root = make_install(tmp_path)
    store = write_run(log_root, RUN, status, run_kind="build")
    (install / "scripts").mkdir(parents=True, exist_ok=True)
    (install / "scripts" / "worktree.py").write_text(_MAKER, encoding="utf-8")
    place = tmp_path / "workspace"
    subprocess.run(["git", "init", "-q", "-b", "work", str(place)], check=True)
    asked = install / "scripts" / "asked.log"
    done: list[str] = []

    def resume(run_id, *, install_root):
        done.extend(asked.read_text(encoding="utf-8").split() if asked.is_file() else [])
        done.append(f"step of {run_id}")

    route = SimpleNamespace(run_kind="build", load_continue=lambda: (
        lambda run_id, *, install_root: {"workspace": str(place), "branch": "work"}, resume))
    registry: Any = {"build-feature": route}
    continuation.continue_run(registry, store, RUN, install,
                              lambda: done.append("started anew"))
    return done, store


def test_the_workspace_is_readied_by_the_maker_before_the_step_runs_again(tmp_path):
    # covers: DK-900f-2
    # angle: seam
    done, _ = _continued(tmp_path, RunStatus.RUNNING)

    assert done == ["locate", "ensure", f"step of {RUN}"]


@pytest.mark.parametrize("status", [RunStatus.FAILED, RunStatus.WAITING_HOST,
                                    RunStatus.COMPLETED])
def test_a_continue_process_that_comes_late_leaves_a_stopped_run_alone(tmp_path, status):
    # covers: DK-900f-2-i
    # angle: discrimination
    done, store = _continued(tmp_path, status)

    assert done == [], "a fresh failure is not retried unasked"
    assert store.get_run(RUN).status is status
