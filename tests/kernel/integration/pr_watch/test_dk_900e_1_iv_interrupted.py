"""DK-900e-1-iv: the next look at the runs shows an interrupted watching and starts it again."""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime

import pytest

from tests.kernel.integration.pr_watch import _support as sup

pytestmark = pytest.mark.shared_layout_reader

AT_1405 = "2026-12-26T14:05:00+00:00"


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
    sup.until(waiting.held, "the started watching to hold watch.lock")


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
    for round_number in range(5):
        waiting.restore()
        _last_look(waiting, json.dumps({"last_look_at": AT_1405}))
        waiting.show(done=6)
        barrier = tmp_path / f"go-{round_number}"
        asked = [sup.command(waiting, tmp_path, *args, mode="real", barrier=str(barrier),
                             name=f"{args[0]}-{round_number}")
                 for args in (["list"], ["status", sup.RUN_ID])]
        barrier.touch()
        for process in asked:
            sup.answer(process)

        # The step is noted before the run asks GitHub, so wait until the run waits again.
        sup.until(lambda: waiting.steps() and waiting.record().status.value == "waiting_host",
                  "the run to be woken and to wait again")
        sup.until(lambda: len(sup.processes_of(waiting.project.log_root, waiting.install)) == 1,
                  "one watching process to be left")

        assert waiting.held()
        assert len(waiting.steps()) == 1, f"round {round_number}: woken more than once"
        # One read by the one watcher's look, one by the run's merge-watch step.
        assert waiting.reads() == 2, f"round {round_number}: {waiting.github.calls()}"
