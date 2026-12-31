"""DK-900e-1-iv: which runs get a watching started, and a start that fails."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from kernel.contracts.enums import RunStatus
from kernel.graphs import run_control
from kernel.persistence.fsutil import file_lock
from tests.kernel.integration.pr_watch import _support as sup
from tests.kernel.run_list_support import make_install, ok, write_run

_NOT_WAITING = {
    "gr-build-00000501": (RunStatus.WAITING_HUMAN, "build"),
    "gr-build-00000502": (RunStatus.RUNNING, "build"),
    "gr-build-00000503": (RunStatus.COMPLETED, "build"),
    "gr-build-00000504": (RunStatus.FAILED, "build"),
    "gr-build-00000505": (RunStatus.CANCELLED, "build"),
    "gr-plan-00000506": (RunStatus.WAITING_HOST, "plan"),
    "run-0000000000000507": (RunStatus.WAITING_HOST, None),
}
WATCHED, FREE = "gr-build-00000301", "gr-build-00000302"


class _Runs:
    """Recorded runs in a minimal install; what `sup.command` needs of a run."""

    def __init__(self, base: Path) -> None:
        self.install, self.log_root = make_install(base)

    def waiting(self, run_id: str, last_look: datetime | None = None) -> Path:
        store = write_run(self.log_root, run_id, RunStatus.WAITING_HOST, run_kind="build")
        folder = store.run_dir(run_id)
        if last_look:
            (folder / "watch.json").write_text(
                json.dumps({"last_look_at": last_look.isoformat()}), encoding="utf-8")
        return folder


@pytest.fixture
def runs(tmp_path, monkeypatch):
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    made = _Runs(tmp_path)
    try:
        yield made
    finally:
        sup.kill_folders(made.log_root, made.install)


def test_a_watched_run_and_a_run_not_waiting_for_a_pull_request_get_no_process(
        runs, tmp_path, monkeypatch):
    # covers: DK-900e-1-iv
    # angle: discrimination
    hours_old = datetime(2026, 12, 26, 3, 0, tzinfo=UTC)
    watched = runs.waiting(WATCHED, hours_old)
    free = runs.waiting(FREE, datetime.now(UTC))  # a fresh look, but nobody watches
    for run_id, (state, kind) in _NOT_WAITING.items():
        write_run(runs.log_root, run_id, state, **({"run_kind": kind} if kind else {}))

    lock_name = sup.watcher().LOCK_FILE
    with file_lock(watched / lock_name):
        listing, report = sup.answer(sup.command(runs, tmp_path, "list"))

        assert report["started"] == [FREE] and report["gh"] == []
        watch = sup.entry(listing, WATCHED)["watch"]
        assert (watch["watched"], watch["started_again"], watch["interrupted"]) == (
            True, False, False), watch
        assert sup.entry(listing, FREE)["watch"]["started_again"] is True
        for run_id in _NOT_WAITING:
            assert sup.entry(listing, run_id)["watch"] is None, run_id
        assert sup.held(watched / lock_name), "the look at the lock broke the watcher's lock"

    started: list[str] = []
    monkeypatch.setattr(sup.watcher(), "start_watching",
                        lambda run_id, **_: started.append(run_id))
    run_control.list_runs(runs.install)
    assert not sup.held(free / lock_name), "the look at the lock kept it"


def test_100_watched_waiting_runs_are_listed_within_one_second(runs, monkeypatch):
    # covers: DK-900e-1-iv
    # angle: boundary
    held = []
    try:
        for number in range(100):
            lock = file_lock(runs.waiting(f"gr-build-{number:08d}") / sup.watcher().LOCK_FILE)
            lock.__enter__()
            held.append(lock)
        durations = []
        for _ in range(3):  # best of three, as DK-900e-2 measures its bound
            began = time.perf_counter()
            listing = run_control.list_runs(runs.install)
            durations.append(time.perf_counter() - began)
        assert min(durations) < 1.0, durations
        assert {item["watch"]["watched"] for item in listing["runs"]} == {True}
    finally:
        for lock in held:
            lock.__exit__(None, None, None)


def test_a_start_that_fails_is_told_on_that_run_and_the_list_is_still_given_in_full(
        runs, capsys):
    # covers: DK-900e-1-iv
    # angle: failure
    broken, fine = "gr-build-00000601", ("gr-build-00000602", "gr-build-00000603")
    (runs.waiting(broken) / "watch.log").mkdir()
    for run_id in fine:
        runs.waiting(run_id)

    listing = ok(["list"], runs.install, capsys)

    assert sorted(item["run_id"] for item in listing["runs"]) == [broken, *fine]
    watch = sup.entry(listing, broken)["watch"]
    assert watch["watched"] is False and watch["started_again"] is False, watch
    assert watch["not_watched_reason"], watch
    for run_id in fine:
        other = sup.entry(listing, run_id)
        assert (other["status"], other["watch"]["started_again"],
                other["watch"]["not_watched_reason"]) == ("waiting_host", True, None), other
    status = ok(["status", broken], runs.install, capsys)
    assert status["watch"]["watched"] is False and status["watch"]["not_watched_reason"]
