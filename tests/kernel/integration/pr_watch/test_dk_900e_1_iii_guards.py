"""DK-900e-1-iii and -iv: the conditions of the wake-up, and how many watchers one list starts."""

from __future__ import annotations

import contextlib
import io
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from kernel.contracts.enums import RunStatus
from kernel.graphs import build_run, run_control, runtime
from kernel.graphs.build_run import api
from kernel.persistence.fsutil import file_lock
from tests.kernel.integration.pr_watch import _support as sup
from tests.kernel.integration.run_feedback import _no_watchers
from tests.kernel.integration.pr_watch.test_dk_900e_1_iii_wake import _cancel
from tests.kernel.run_list_support import make_install, write_run

pytestmark = pytest.mark.shared_layout_reader

EVENT = {"event": "checks", "checks_done": 6, "checks_total": 6, "merged": False}


def _cancelled_but_waiting(waiting: Any, base: Path) -> None:
    """A recorded cancel on a run whose status still says it waits.

    Written to the file: the store refuses this write, and only an older kernel could leave it.
    """
    with contextlib.redirect_stdout(io.StringIO()):
        _cancel(waiting, base)
    store = waiting.project.store()
    record = store.get_run(sup.RUN_ID)
    again = record.model_copy(update={"status": RunStatus.WAITING_HOST})
    (waiting.run_dir / "run.json").write_text(again.model_dump_json(), encoding="utf-8")


@pytest.mark.parametrize("meanwhile", ["cancel-recorded", "no-longer-waiting"])
def test_the_write_to_running_needs_the_run_as_read_and_no_cancel(
        waiting, tmp_path, monkeypatch, meanwhile):
    # covers: DK-900e-1-iii
    # angle: discrimination
    waiting.show(done=6)
    real = api.snapshot

    def snapshot(env: Any) -> Any:
        found = real(env)
        if meanwhile == "cancel-recorded":
            _cancelled_but_waiting(waiting, tmp_path)
        else:
            runtime.set_run_status(waiting.project.store(), sup.RUN_ID, RunStatus.COMPLETED,
                                   "test")
        return found

    monkeypatch.setattr(api, "snapshot", snapshot)

    with pytest.raises(ValueError):
        build_run.resume_build_run(sup.RUN_ID, EVENT, install_root=waiting.install)

    expected = "waiting_host" if meanwhile == "cancel-recorded" else "completed"
    assert waiting.record().status.value == expected and waiting.steps() == []


def test_a_recorded_cancel_ends_the_watching_whatever_the_status_says(waiting, tmp_path):
    # covers: DK-900e-1-iii
    # angle: discrimination
    waiting.show(done=6)
    _cancelled_but_waiting(waiting, tmp_path)

    assert waiting.watch(sup.Looks(limit=3))

    assert waiting.github.calls() == [] and waiting.steps() == []


@pytest.mark.parametrize("case", ["older-run-still-running", "report-of-another-app"])
def test_a_check_that_has_not_reported_is_not_taken_from_another_run(waiting, case):
    # covers: DK-900e-1-iii
    # angle: discrimination
    def run(number: int, result: str | None, **more: Any) -> dict:
        return {"id": number, "suite": number, "name": "ci", "conclusion": result, **more}

    if case == "older-run-still-running":
        required: list[Any] = ["ci"]
        before = [run(1, None, status="in_progress"), run(2, "success")]
        after = [run(1, "success"), run(2, "success")]
    else:
        required = [{"context": "ci", "integration_id": 7}]
        before = [run(1, "success", app=999)]
        after = [run(2, "success", app=7)]
    waiting.show(rules=required, checks={}, runs=before)

    def finish() -> None:
        assert waiting.steps() == [], "woken although the required check has not reported"
        waiting.show(rules=required, checks={}, runs=after)

    waiting.watch(sup.Looks(finish, None))

    assert len(waiting.steps()) == 1


def test_the_reported_commit_is_on_disk_right_after_the_wake_up(waiting):
    # covers: DK-900e-1-iii
    # angle: boundary
    waiting.show(done=6)

    waiting.watch(sup.Looks())
    assert waiting.watch_json()["reported_commit"] == sup.HEAD
    waiting.watch(sup.Looks())

    assert len(waiting.steps()) == 1


def test_one_list_starts_at_most_five_watchers_and_the_next_the_next_five(tmp_path, monkeypatch):
    # covers: DK-900e-1-iv
    # angle: boundary
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    install, log_root = make_install(tmp_path)
    for number in range(12):
        write_run(log_root, f"gr-build-{number:08d}", RunStatus.WAITING_HOST, run_kind="build")
    held: list[Any] = []

    def start(run_id: str, **_: Any) -> None:
        lock = file_lock(log_root / "runs" / run_id / sup.watcher().LOCK_FILE)
        lock.__enter__()
        held.append(lock)

    monkeypatch.setattr(sup.watcher(), "start_watching", start)
    try:
        for expected in (5, 10, 12):
            runs = [item["watch"] for item in run_control.list_runs(install)["runs"]]
            assert len(held) == expected
            waiting_still = [item for item in runs if not item["watched"]]
            assert len(waiting_still) == 12 - expected
            assert all("yet" in item["not_watched_reason"] and not item["started_again"]
                       for item in waiting_still)
    finally:
        for lock in held:
            lock.__exit__(None, None, None)


def test_tests_cannot_reach_the_real_gh():
    # covers: DK-900e-1-iii
    # angle: boundary
    found = shutil.which("gh")

    assert found is None or "no-real-gh" in found, found


def test_the_clean_up_of_one_test_folder_spares_a_folder_that_only_starts_the_same(tmp_path):
    # covers: DK-900e-1-iii
    # angle: boundary
    sleepers = {}
    for name in ("popen-gw1", "popen-gw10"):
        folder = tmp_path / name
        folder.mkdir()
        sleepers[name] = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(120)", "x_driver.py", str(folder)],
            cwd=tmp_path)
    try:
        _no_watchers.end_processes(tmp_path / "popen-gw1")

        assert sleepers["popen-gw1"].wait(30) is not None
        assert sleepers["popen-gw10"].poll() is None, "the clean-up reached into another folder"
    finally:
        for sleeper in sleepers.values():
            sleeper.kill()
            sleeper.wait(30)
