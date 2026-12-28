"""DK-900e-1-iv: the next look at the runs shows an interrupted watching and starts it again."""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime

import pytest

from kernel.persistence.fsutil import file_lock
from tests.kernel.integration.pr_watch import _support as sup

pytestmark = pytest.mark.shared_layout_reader

AT_1405 = "2026-12-26T14:05:00+00:00"
#: The lock a watching process of the earlier version holds for as long as it lives.
OLD_LOCK = "watch.lock"


def _last_look(waiting, text: str) -> None:
    (waiting.run_dir / "watch.json").write_text(text, encoding="utf-8")


@pytest.mark.parametrize("command", ["list", "status"])
def test_list_and_status_say_interrupted_since_the_last_look_and_started_again(
        waiting, tmp_path, command):
    # covers: DK-900e-1-iv
    # angle: criterion
    _last_look(waiting, json.dumps({"last_look_at": AT_1405}))
    waiting.show(faults={"pulls/301": "hang"})
    before = waiting.run_bytes()
    args = [command] if command == "list" else [command, sup.RUN_ID]
    started = time.monotonic()

    answered, report = sup.answer(sup.command(waiting, tmp_path, *args, mode="real"))

    assert time.monotonic() - started < 25, "the command waited for the first look"
    assert report["gh"] == [], "the command talked to GitHub itself"
    shown = sup.entry(answered) if command == "list" else answered
    watch = shown["watch"]
    assert shown["status"] == "waiting_host"
    assert (watch["interrupted"], watch["started_again"], watch["watched"],
            watch["not_watched_reason"]) == (True, True, True, None), watch
    assert datetime.fromisoformat(watch["last_look_at"]) == datetime.fromisoformat(AT_1405)
    assert waiting.run_bytes() == before
    sup.until(waiting.held, "the started watching to hold watch-2.lock")


@pytest.mark.parametrize("saved", [None, "{damaged"], ids=["no-watch-json", "damaged"])
def test_a_waiting_run_without_a_recorded_look_says_started_not_interrupted(
        waiting, tmp_path, saved):
    # covers: DK-900e-1-iv
    # angle: boundary
    if saved is not None:
        _last_look(waiting, saved)

    listing, report = sup.answer(sup.command(waiting, tmp_path, "list"))

    watch = sup.entry(listing)["watch"]
    assert (watch["started_again"], watch["interrupted"], watch["last_look_at"]) == (
        True, False, None), watch
    assert report["started"] == [sup.RUN_ID]


def test_the_restarted_watcher_looks_at_once(waiting):
    # covers: DK-900e-1-iv
    # angle: criterion
    _last_look(waiting, json.dumps({"last_look_at": AT_1405}))
    waiting.show(done=6)

    def already_woken() -> None:
        assert len(waiting.steps()) == 1, "it waited for an interval before the first look"

    waiting.watch(sup.Looks(already_woken))

    already_woken()


@pytest.mark.skipif(sys.platform == "win32",
                    reason="the started watcher needs the shebang gh of the stand-in")
def test_two_requests_at_the_same_moment_leave_one_watcher_and_one_wake_up(waiting, tmp_path):
    # covers: DK-900e-1-iv
    # angle: discrimination
    def ask_both(round_name: str) -> None:
        """`list` and `status` in two processes, released at the same moment."""
        barrier = tmp_path / f"go-{round_name}"
        asked = [sup.command(waiting, tmp_path, *args, mode="real", barrier=str(barrier),
                             name=f"{args[0]}-{round_name}")
                 for args in (["list"], ["status", sup.RUN_ID])]
        barrier.touch()
        for process in asked:
            sup.answer(process)

    def watching() -> int:
        return len(sup.processes_of(waiting.project.log_root, waiting.install))

    for round_number in range(5):
        # While a check runs: the two requests leave one watcher, and it looked once.
        waiting.restore()
        _last_look(waiting, json.dumps({"last_look_at": AT_1405}))
        waiting.show(done=5)
        ask_both(f"running-{round_number}")
        sup.until(lambda: waiting.reads() and waiting.held() and watching() == 1,
                  "one watching process to be left")
        assert waiting.reads() == 1, f"round {round_number}: {waiting.github.calls()}"
        assert waiting.steps() == []

        # Finished checks: the run is woken once and asks, and no watching is left.
        waiting.restore()
        _last_look(waiting, json.dumps({"last_look_at": AT_1405}))
        waiting.show(done=6)
        ask_both(f"finished-{round_number}")

        sup.until(lambda: waiting.record().status.value == "waiting_human",
                  "the run to be woken and to ask")
        sup.until(lambda: watching() == 0, "the watching to end")

        assert not waiting.held()
        assert len(waiting.steps()) == 1, f"round {round_number}: woken more than once"
        waiting.assert_asks()
        # One read by the one watcher's look, one by the run before it takes the news.
        assert waiting.reads() == 2, f"round {round_number}: {waiting.github.calls()}"


@pytest.mark.skipif(sys.platform == "win32",
                    reason="the started watcher needs the shebang gh of the stand-in")
@pytest.mark.parametrize("command", ["list", "status"])
def test_a_run_whose_old_watching_still_holds_its_lock_gets_a_new_one_and_is_asked(
        waiting, tmp_path, command):
    # covers: BO-4600i-1-vii
    # angle: real_artifact
    _last_look(waiting, json.dumps({"reported_commit": sup.HEAD, "last_look_at": AT_1405}))
    waiting.show(done=6)
    args = [command] if command == "list" else [command, sup.RUN_ID]

    with file_lock(waiting.run_dir / OLD_LOCK):  # the old process, which never wakes this run
        answered, _ = sup.answer(sup.command(waiting, tmp_path, *args, mode="real"))
        watch = (sup.entry(answered) if command == "list" else answered)["watch"]
        assert watch["started_again"] is True, watch
        sup.until(lambda: waiting.record().status.value == "waiting_human",
                  "the run to be woken and to ask")
        sup.until(lambda: not sup.processes_of(waiting.project.log_root, waiting.install),
                  "the new watching to end")

    assert len(waiting.steps()) == 1
    waiting.assert_asks()
